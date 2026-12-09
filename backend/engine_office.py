import csv
import html
import io
import json
import re
import textwrap
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, time
from html.parser import HTMLParser
from itertools import chain, islice
from pathlib import Path

from . import engine_data, engine_extra, engine_libreoffice, engine_pdf
from .engine_archives import archive_entries
from .engine_common import Tool, number, read_text

DOCUMENT_INPUTS = ("docx", "odt", "txt", "md", "html") + (("rtf",) if engine_extra.installed("striprtf") else ())
DOCUMENT_OUTPUTS = ("docx", "txt", "md", "html", "pdf")
SHEETS = ("xlsx", "ods", "csv", "tsv", "json")
SLIDES = ("pptx", "odp")
EBOOKS = ("epub", "fb2", "txt", "html", "pdf")
SHEET_INDEX = number("sheet", "Sheet number", 1, 1, 200)
TABLE_SETTINGS = (SHEET_INDEX, engine_data.ENCODING, engine_data.DELIMITER)
MAX_CELLS = 250_000
PREVIEW_ROWS = 12
PREVIEW_COLS = 12
PREVIEW_SLIDES = 4
PACKAGE_TYPES = {
    "application/vnd.oasis.opendocument.text": "odt",
    "application/vnd.oasis.opendocument.spreadsheet": "ods",
    "application/vnd.oasis.opendocument.presentation": "odp",
    "application/epub+zip": "epub",
}


def zip_format(source):
    try:
        with zipfile.ZipFile(source) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" in names:
                candidates = [fmt for member, fmt in (("word/document.xml", "docx"), ("xl/workbook.xml", "xlsx"),
                                                      ("ppt/presentation.xml", "pptx")) if member in names]
                if len(candidates) != 1:
                    raise ValueError("The XML Office package does not have a supported document type.")
                return candidates[0]
            if "mimetype" in names and archive.getinfo("mimetype").file_size <= 200:
                mime = archive.read("mimetype").decode("ascii", "ignore")
                return PACKAGE_TYPES.get(mime, "zip")
            return "zip"
    except (zipfile.BadZipFile, OSError, RuntimeError):
        raise ValueError("The ZIP or office package is corrupt or unreadable.") from None


def checked_package(source, format):
    with archive_entries(source, "zip") as (entries, opener):
        for name, size, member in entries:
            lowered = name.lower()
            if "vbaproject" in lowered or lowered.startswith(("scripts/", "basic/")) or lowered.endswith(".vba"):
                raise ValueError("Documents containing macros are unsupported.")
            if format == "epub" and lowered in ("meta-inf/encryption.xml", "meta-inf/rights.xml"):
                raise ValueError("This tool accepts only EPUBs without protected content.")
            if lowered.endswith((".xml", ".rels", ".opf", ".xhtml", ".ncx", ".fb2")):
                if size > 12 * 1024 * 1024:
                    raise ValueError("A document component exceeds its size limit.")
                with opener(member) as handle:
                    data = handle.read(size + 1).replace(b"\x00", b"")
                upper = data.upper()
                if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper or b"MACROENABLED" in upper:
                    raise ValueError("Documents with custom XML entities or macro-enabled content are unsupported.")


class _TextHTML(HTMLParser):
    BLOCKS = frozenset(("address", "article", "blockquote", "br", "div", "h1", "h2", "h3", "h4", "hr",
                        "li", "main", "p", "section", "table", "tr", "ul", "ol", "pre"))
    SKIP = frozenset(("script", "style", "template", "head", "noscript", "iframe", "svg", "object"))

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.BLOCKS:
            self.parts.append("\n")
        elif tag in ("td", "th") and not self.hidden:
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif not self.hidden and tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, value):
        if not self.hidden:
            self.parts.append(value)

    def lines(self):
        return [line.strip() for line in "".join(self.parts).splitlines() if line.strip()]


def html_lines(content):
    parser = _TextHTML()
    parser.feed(content)
    parser.close()
    return parser.lines()


def node_lines(root, names):
    return ["".join(element.itertext()).strip() for element in root.iter()
            if element.tag.split("}")[-1] in names and "".join(element.itertext()).strip()]


def epub_lines(source):
    with zipfile.ZipFile(source) as archive:
        container = ET.fromstring(archive.read("META-INF/container.xml"))
        rootfile = container.find(".//{*}rootfile")
        if rootfile is None:
            raise ValueError("The EPUB has no readable package.")
        content = rootfile.get("full-path")
        package = ET.fromstring(archive.read(content))
        base = Path(content).parent
        manifest = {item.get("id"): item.get("href", "") for item in package.findall(".//{*}manifest/{*}item")
                    if item.get("media-type") in ("application/xhtml+xml", "text/html")}
        chapters = []
        for item in package.findall(".//{*}spine/{*}itemref"):
            href = manifest.get(item.get("idref"))
            if href and not re.search(r"[:?#%]", href):
                name = (base / href).as_posix()
                chapter = archive.read(name).decode("utf-8-sig")
                chapters.extend(html_lines(chapter))
            if sum(map(len, chapters)) > 2_000_000:
                raise ValueError("The eBook text exceeds the processing limit.")
    return chapters


def document_lines(source, format):
    if format == "rtf":
        return engine_extra.rtf_text(source).splitlines()
    if format == "pdf":
        return [line for page in engine_pdf.load(source).pages
                for line in (page.extract_text() or "").splitlines()]
    if format in ("docx", "odt", "epub"):
        checked_package(source, format)
    if format == "docx":
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        document = Document(str(source))
        result = []
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                result.append(block.text)
            elif isinstance(block, Table):
                result.extend("\t".join(cell.text for cell in row.cells) for row in block.rows)
        return result
    if format == "odt":
        with zipfile.ZipFile(source) as archive:
            return node_lines(ET.fromstring(archive.read("content.xml")), ("p", "h"))
    if format == "epub":
        return epub_lines(source)
    content = read_text(source)
    if format == "html":
        return html_lines(content)
    if format == "fb2":
        if re.search(r"<!DOCTYPE|<!ENTITY", content, re.IGNORECASE):
            raise ValueError("XML document types and entities are unsupported.")
        root = ET.fromstring(content)
        return node_lines(root, ("p", "subtitle"))
    if format == "md":
        return [re.sub(r"^\s{0,3}(?:#{1,6}|[-*+])\s+", "", line) for line in content.splitlines()]
    return content.splitlines()


def font_name():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not path.exists():
        return "Helvetica"
    if "ConvertHubSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ConvertHubSans", str(path)))
    return "ConvertHubSans"


def plain_pdf(lines, target):
    from reportlab.pdfgen.canvas import Canvas

    if sum(len(line) for line in lines) > 600_000:
        raise ValueError("The selected text is too long to lay out as a PDF.")
    canvas = Canvas(str(target), pagesize=(595, 842))
    y = 795
    font = font_name()
    canvas.setFont(font, 10)
    for original in lines:
        for line in textwrap.wrap(original.replace("\t", "    "), 92) or [""]:
            if y < 42:
                canvas.showPage()
                canvas.setFont(font, 10)
                y = 795
            canvas.drawString(42, y, line)
            y -= 14
    canvas.showPage()
    canvas.save()


def write_epub(lines, target):
    identifier = str(uuid.uuid4())
    content = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    package = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="book-id" version="3.0" xml:lang="en">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="book-id">urn:uuid:{identifier}</dc:identifier>
<dc:title>Converted document</dc:title><dc:language>en</dc:language>
<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata>
<manifest><item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest>
<spine><itemref idref="chapter"/></spine></package>'''
    container = '''<?xml version="1.0" encoding="utf-8"?>
<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">
<rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'''
    nav = '''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>Contents</title></head><body><nav epub:type="toc"><ol><li><a href="chapter.xhtml">Document</a></li></ol></nav></body></html>'''
    chapter = f'''<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Document</title></head><body>{content}</body></html>'''
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for name, value in (("META-INF/container.xml", container), ("book.opf", package),
                            ("nav.xhtml", nav), ("chapter.xhtml", chapter)):
            archive.writestr(name, value)


def write_doc(lines, output, target):
    if output == "pdf":
        plain_pdf(lines, target)
    elif output == "docx":
        from docx import Document
        document = Document()
        for line in lines:
            document.add_paragraph(line)
        document.save(str(target))
    elif output == "html":
        paragraphs = "".join(f"<p>{html.escape(line)}</p>\n" for line in lines)
        target.write_text('<!doctype html>\n<html lang="en"><meta charset="utf-8">'
                          '<title>Converted document</title><body>' + paragraphs + '</body></html>', encoding="utf-8")
    elif output == "epub":
        write_epub(lines, target)
    elif output == "fb2":
        paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
        target.write_text('<?xml version="1.0" encoding="utf-8"?>'
                          '<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
                          '<description><title-info><genre>unrecognised</genre><author><nickname>Unknown</nickname></author>'
                          '<book-title>Converted document</book-title><lang>en</lang></title-info>'
                          '<document-info><author><nickname>ConvertHub</nickname></author>'
                          '<date>2026-01-01</date><id>' + str(uuid.uuid4()) + '</id><version>1.0</version></document-info>'
                          '</description><body><section>' + paragraphs + '</section></body></FictionBook>', encoding="utf-8")
    else:
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def docs(sources, formats, output, settings, target):
    if output == "pdf" and formats[0] in ("docx", "odt") and engine_libreoffice.available():
        return engine_libreoffice.render(sources, formats, output, settings, target)
    lines = document_lines(sources[0], formats[0])
    if not lines or not any(line.strip() for line in lines):
        raise ValueError("No visible, extractable text was found in this source.")
    write_doc(lines, output, target)


def value_for_tabular(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if type(value) in (str, int, float, bool, type(None)):
        return value
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def normalize_rows(rows):
    if not rows:
        raise ValueError("The selected sheet is empty.")
    width = max(map(len, rows))
    if not 0 < width <= engine_data.MAX_COLUMNS or len(rows) * width > MAX_CELLS:
        raise ValueError("This sheet exceeds the supported row or column limit.")
    raw_headers = [str(cell).strip() if cell is not None else "" for cell in rows[0]]
    headers = []
    for idx in range(width):
        title = raw_headers[idx] if idx < len(raw_headers) and raw_headers[idx] else f"Column {idx + 1}"
        base = title
        duplicate = 2
        while title in headers:
            title = f"{base} ({duplicate})"
            duplicate += 1
        headers.append(title)
    return headers, [dict(zip(headers, map(value_for_tabular, row))) for row in rows[1:]]


def ods_rows(source, sheet, limit=None):
    checked_package(source, "ods")
    with zipfile.ZipFile(source) as archive:
        root = ET.fromstring(archive.read("content.xml"))
    table_ns = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    tables = root.findall(f".//{table_ns}table")
    if sheet > len(tables):
        raise ValueError("The requested sheet does not exist.")
    rows = []
    for row in tables[sheet - 1].iter(f"{table_ns}table-row"):
        values = []
        for cell in row:
            if cell.tag not in (f"{table_ns}table-cell", f"{table_ns}covered-table-cell"):
                continue
            value = " ".join(node_lines(cell, ("p",)))
            copies = int(cell.get(f"{table_ns}number-columns-repeated", "1"))
            if value and len(values) + copies > engine_data.MAX_COLUMNS:
                raise ValueError("The selected sheet exceeds the column limit.")
            values += [value] * min(engine_data.MAX_COLUMNS - len(values), copies)
        while values and not values[-1]:
            values.pop()
        row_count = int(row.get(f"{table_ns}number-rows-repeated", "1"))
        if not values and row_count > 1:
            continue
        if len(rows) + row_count > 50000 or (len(rows) + row_count) * len(values) > MAX_CELLS:
            raise ValueError("The selected sheet exceeds the row limit.")
        if limit is not None:
            row_count = min(row_count, limit - len(rows))
        rows.extend([values] * row_count)
        if limit is not None and len(rows) >= limit:
            break
    return rows


def read_table(source, format, settings):
    if format == "xlsx":
        from openpyxl import load_workbook
        checked_package(source, "xlsx")
        with source.open("rb") as stream:
            workbook = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
            try:
                sheet = settings.get("sheet", 1)
                if sheet > len(workbook.worksheets):
                    raise ValueError("The requested sheet does not exist.")
                active = workbook.worksheets[sheet - 1]
                active.reset_dimensions()
                rows, cells = [], 0
                for row in active.iter_rows(values_only=True):
                    cells += len(row)
                    if cells > MAX_CELLS or len(rows) >= 50000 or len(row) > engine_data.MAX_COLUMNS:
                        raise ValueError("This sheet exceeds the supported row or column limit.")
                    rows.append(row)
                return normalize_rows(rows)
            finally:
                workbook.close()
    if format == "ods":
        return normalize_rows(ods_rows(source, settings.get("sheet", 1)))
    data = read_text(source, settings.get("encoding", "utf-8-sig"))
    if format == "json":
        return engine_data.table_records(engine_data.read_data(data, "json"))
    return engine_data.read_csv(data, "\t" if format == "tsv" else settings.get("delimiter", ","))


def sheet_preview(sources, formats, output, settings, target):
    source, format = sources[0], formats[0]
    sheet = settings["sheet"] if format in ("xlsx", "ods") else 1
    limit = PREVIEW_ROWS + 2
    if format == "xlsx":
        from openpyxl import load_workbook
        checked_package(source, format)
        with source.open("rb") as handle:
            workbook = load_workbook(handle, read_only=True, data_only=True, keep_links=False)
            try:
                if sheet > len(workbook.worksheets):
                    raise ValueError("The requested sheet does not exist.")
                iterator = workbook.worksheets[sheet - 1].iter_rows(
                    values_only=True, max_row=limit, max_col=PREVIEW_COLS + 1)
                rows = [list(row) for row in iterator]
                last_filled_column = max((index + 1 for row in rows for index, value in enumerate(row)
                                          if value is not None), default=0)
                rows = [row[:last_filled_column] for row in rows]
                while rows and not any(value is not None for value in rows[-1]):
                    rows.pop()
            finally:
                workbook.close()
    elif format == "ods":
        rows = ods_rows(source, sheet, limit)
    else:
        data = read_text(source, settings["encoding"])
        if format == "json":
            columns, records = engine_data.table_records(engine_data.read_data(data, format))
            rows = [columns, *([record.get(column) for column in columns] for record in records[:limit - 1])]
        else:
            delimiter = "\t" if format == "tsv" else settings["delimiter"]
            rows = list(islice(csv.reader(io.StringIO(data, newline=""), delimiter=delimiter, strict=True), limit))
    max_columns = max(map(len, rows), default=0)
    if max_columns < 1:
        raise ValueError("The selected sheet is empty.")
    truncated = len(rows) > PREVIEW_ROWS + 1 or max_columns > PREVIEW_COLS
    visible = [row[:PREVIEW_COLS] for row in rows[:PREVIEW_ROWS + 1]]
    columns, records = normalize_rows(visible)

    def cell(value):
        if isinstance(value, str):
            return value[:256]
        return value

    payload = {"columns": [column[:256] for column in columns],
               "rows": [[cell(record.get(column)) for column in columns] for record in records],
               "sheet": sheet, "truncated": truncated}
    target.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def write_xlsx(sheets, target):
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell

    workbook = Workbook(write_only=True)
    for title, columns, data in sheets:
        sheet = workbook.create_sheet(title)
        for row in chain((columns,), ([record.get(column) for column in columns] for record in data)):
            cells = []
            for value in row:
                cell = WriteOnlyCell(sheet, value=value_for_tabular(value))
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
    workbook.save(str(target))


def spreadsheets(sources, formats, output, settings, target):
    headers, records = read_table(sources[0], formats[0], settings)
    if output == "xlsx":
        write_xlsx([("Data", headers, records)], target)
    elif output == "pdf":
        plain_pdf(["    ".join(headers), *("    ".join(str(row.get(column, "") or "") for column in headers)
                                           for row in records)], target)
    elif output in ("csv", "tsv"):
        engine_data.write_csv(target, headers, records, "\t" if output == "tsv" else settings.get("delimiter", ","))
    else:
        engine_data.write_data(records, output, target)


def slide_texts(source, format, limit=None):
    checked_package(source, format)
    if format == "pptx":
        from pptx import Presentation
        presentation = Presentation(str(source))
        per_slide = [[shape.text for shape in slide.shapes if shape.has_text_frame]
                     for slide in islice(presentation.slides, limit)]
    else:
        with zipfile.ZipFile(source) as archive:
            root = ET.fromstring(archive.read("content.xml"))
        pages = (slide for slide in root.iter()
                 if slide.tag == "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}page")
        per_slide = [node_lines(slide, ("p", "h")) for slide in islice(pages, limit)]
    if not per_slide or len(per_slide) > 120:
        raise ValueError("The presentation must contain between 1 and 120 slides.")
    return per_slide


def slide_preview(sources, formats, output, settings, target):
    pages = slide_texts(sources[0], formats[0], PREVIEW_SLIDES + 1)
    payload = {
        "slides": [{"number": index, "text": "\n".join(lines)[:600]}
                   for index, lines in enumerate(pages[:PREVIEW_SLIDES], 1)],
        "truncated": len(pages) > PREVIEW_SLIDES,
    }
    target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def slides(sources, formats, output, settings, target):
    if output == "pdf" and engine_libreoffice.available():
        return engine_libreoffice.render(sources, formats, output, settings, target)
    per_slide = slide_texts(sources[0], formats[0], 121)
    sections = ["\n".join([f"Slide {i}", *lines]) for i, lines in enumerate(per_slide, 1)]
    if output == "zip":
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for idx, section in enumerate(sections, 1):
                archive.writestr(f"slide-{idx:03}.txt", section)
    else:
        write_doc("\n\n".join(sections).splitlines(), output, target)


def pdf_to_office(sources, formats, output, settings, target):
    if output == "docx":
        pages = engine_pdf.load(sources[0]).pages
        lines = [line for page in pages for line in (page.extract_text() or "").splitlines()]
        if not lines:
            raise ValueError("No selectable text was found. Run OCR first for scanned PDFs.")
        write_doc(lines, "docx", target)
    elif output == "xlsx":
        import pdfplumber

        engine_pdf.load(sources[0])
        sheets = []
        cells = 0
        with pdfplumber.open(sources[0]) as document:
            if len(document.pages) > 75:
                raise ValueError("PDF table extraction is limited to 75 pages.")
            for index, page in enumerate(document.pages, 1):
                for table_index, table in enumerate(page.extract_tables(), 1):
                    if not table:
                        continue
                    cells += sum(map(len, table))
                    if cells > MAX_CELLS or len(sheets) >= 120:
                        raise ValueError("The extracted tables exceed the output limit.")
                    sheets.append((f"Page {index} Table {table_index}", *normalize_rows(table)))
        if not sheets:
            raise ValueError("No tables with detectable cell boundaries were found.")
        write_xlsx(sheets, target)
    elif output == "pptx":
        from pptx import Presentation
        from pptx.util import Inches

        presentation = Presentation()
        presentation.slide_width, presentation.slide_height = Inches(10), Inches(7.5)
        with engine_pdf.rendered(sources[0]) as pages:
            for image, _, _ in pages:
                slide = presentation.slides.add_slide(presentation.slide_layouts[6])
                scale = min(presentation.slide_width / image.width, presentation.slide_height / image.height)
                width, height = int(image.width * scale), int(image.height * scale)
                stream = io.BytesIO()
                image.save(stream, format="JPEG", quality=88)
                stream.seek(0)
                slide.shapes.add_picture(stream, (presentation.slide_width - width) // 2,
                                         (presentation.slide_height - height) // 2, width, height)
        presentation.save(str(target))


def tools():
    extracted = "Text is reconstructed in reading order. Images, advanced layout and interactive content are discarded."
    tabular = "Exports only the selected sheet. Formatting and formulas are discarded; cached formula values are used when available."
    word_pdf_limit = engine_libreoffice.LIMITATIONS if engine_libreoffice.available() else extracted
    slide_text = "Only visible shape text is recovered. Layout, images and animations are discarded."
    slide_pdf_limit = engine_libreoffice.LIMITATIONS if engine_libreoffice.available() else slide_text
    return (
        Tool("convert-document", "Convert document", "Rebuild a document from its visible text.", "Document",
             DOCUMENT_INPUTS, DOCUMENT_OUTPUTS, docs, limitations=extracted),
        Tool("word-to-pdf", "Word to PDF", "Export a Word or OpenDocument text file as PDF.", "PDF",
             ("docx", "odt"), ("pdf",), docs, limitations=word_pdf_limit),
        Tool("html-to-pdf", "HTML to PDF", "Render readable page text into a simple PDF layout.", "PDF",
             ("html",), ("pdf",), docs, limitations="Scripts, CSS, images and remote resources are ignored."),
        Tool("pdf-to-word", "PDF to Word", "Rebuild editable Word paragraphs from selectable PDF text.", "PDF",
             ("pdf",), ("docx",), pdf_to_office, limitations=extracted),
        Tool("pdf-to-excel", "PDF to Excel", "Extract detectable PDF tables into an Excel workbook.", "PDF",
             ("pdf",), ("xlsx",), pdf_to_office, limitations="Table detection works best with visible cell boundaries. Up to 75 pages."),
        Tool("pdf-to-powerpoint", "PDF to PowerPoint", "Create one slide image for each PDF page.", "PDF",
             ("pdf",), ("pptx",), pdf_to_office, limitations="Slide images preserve visible layout. Their contents are not editable."),
        Tool("convert-spreadsheet", "Convert spreadsheet", "Export one sheet or table into a new format.", "Spreadsheet",
             SHEETS, ("xlsx", "csv", "tsv", "json", "pdf"), spreadsheets, TABLE_SETTINGS, limitations=tabular),
        Tool("preview-sheet", "Preview spreadsheet", "Preview up to twelve rows and twelve columns from the selected sheet.",
             "Spreadsheet", SHEETS, ("json",), sheet_preview, TABLE_SETTINGS, limitations=tabular),
        Tool("excel-to-pdf", "Excel to PDF", "Create a text-layout PDF report from a selected sheet.", "PDF",
             ("xlsx", "ods"), ("pdf",), spreadsheets, (SHEET_INDEX,), limitations=tabular),
        Tool("preview-slides", "Preview slides", "Preview short text excerpts from the first four slides.", "Presentation",
             SLIDES, ("json",), slide_preview, limitations=slide_text),
        Tool("extract-slides", "Extract slide text", "Export slide text as TXT or save a separate TXT per slide in a ZIP.", "Presentation",
             SLIDES, ("txt", "zip"), slides, limitations=slide_text),
        Tool("powerpoint-to-pdf", "PowerPoint to PDF", "Export a PowerPoint or OpenDocument presentation to PDF.", "PDF",
             SLIDES, ("pdf",), slides, limitations=slide_pdf_limit),
        Tool("convert-ebook", "Convert eBook", "Rebuild the readable text of a DRM-free eBook.", "eBook",
             EBOOKS, EBOOKS, docs, limitations="Only readable text is rebuilt. Layout and images are discarded. Protected files are rejected."),
    )
