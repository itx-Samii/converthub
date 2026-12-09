import io
import json
import re
import zipfile
from contextlib import closing, contextmanager

import pypdfium2 as pdfium
from pypdfium2 import raw as pdfium_raw
from PIL import ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import FreeText
from pypdf.errors import PyPdfError
from pypdf.generic import NameObject, RectangleObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from .engine_common import Tool, choice, control, number, text

PDF = ("pdf",)
PAGE_RANGE = text("pages", "Pages", required=True, placeholder="e.g. 2, 5-8, 1")
PAGE_NUMBER = number("page", "Page number", 1, 1, 300)
POSITION = (number("x", "Left in points", 45, 0, 20000), number("y", "Top in points", 45, 0, 20000))
DIMENSIONS = (number("width", "Width in points", 120, 1, 20000),
              number("height", "Height in points", 30, 1, 20000))
PASSWORD = control("password", "PDF password", "password", default="", required=True)
MAX_PAGES = 300
MAX_RENDER_PAGES = 120
LOSS_OF_TEXT = "Creates a raster PDF. Selectable text, form fields and links are discarded."
IMAGE_EXPORT = "A single-image download requires a single-page PDF. Use the page export tools for multi-page documents."


def load(source, password=None, *, allow_locked=False):
    try:
        reader = PdfReader(source, strict=False)
        if reader.is_encrypted:
            if allow_locked:
                return reader
            if password is None or not reader.decrypt(password):
                raise ValueError("This PDF is password protected or the supplied password is incorrect.")
        if len(reader.pages) == 0 or len(reader.pages) > MAX_PAGES:
            raise ValueError(f"The PDF must contain between 1 and {MAX_PAGES} pages.")
        return reader
    except (PyPdfError, OSError, KeyError, TypeError, RecursionError):
        raise ValueError("The PDF is unreadable or corrupt.") from None


def select_pages(settings, count):
    selection = settings["pages"]
    values = []
    for part in selection.split(","):
        match = re.fullmatch(r"\s*(\d{1,3})(?:\s*-\s*(\d{1,3}))?\s*", part)
        if not match:
            raise ValueError("Use comma-separated page numbers or ranges, such as 1, 3-5.")
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if not 1 <= first <= last <= count:
            raise ValueError(f"Select existing pages between 1 and {count}.")
        values.extend(range(first - 1, last))
        if len(values) > MAX_PAGES:
            raise ValueError("The page selection exceeds the output page limit.")
    return values


def check_page(settings, count):
    index = settings["page"] - 1
    if index >= count:
        raise ValueError(f"Choose a page between 1 and {count}.")
    return index


def add_page(writer, page, *, annotations=False):
    exclusions = ["/AA", "/B", "/PresSteps"]
    if not annotations:
        exclusions.append("/Annots")
    writer.add_page(page, excluded_keys=exclusions)


def remove_actions(writer):
    for key in ("/OpenAction", "/AA", "/Names", "/Collection", "/AF", "/Perms"):
        writer.root_object.pop(NameObject(key), None)
    if form := writer.root_object.get("/AcroForm"):
        form.get_object().pop(NameObject("/XFA"), None)
    for page in writer.pages:
        for key in ("/AA", "/PresSteps", "/AF", "/B"):
            page.pop(NameObject(key), None)
        widgets = page.get("/Annots", ())
        for annotation in list(widgets):
            content = annotation.get_object()
            if content.get("/Subtype") != "/Widget":
                widgets.remove(annotation)
                continue
            content.pop(NameObject("/AA"), None)
            content.pop(NameObject("/A"), None)


def write_pdf(writer, target):
    if not 0 < len(writer.pages) <= MAX_PAGES:
        raise ValueError("The result would contain too many pages or no pages.")
    writer.write(target)


def combine(sources, formats, output, settings, target):
    writer = PdfWriter()
    for source in sources:
        for page in load(source).pages:
            if len(writer.pages) >= MAX_PAGES:
                raise ValueError("The result would exceed the page limit.")
            add_page(writer, page)
    write_pdf(writer, target)


def overlay(page, action, settings, page_index):
    page.transfer_rotation_to_content()
    width, height = map(float, (page.mediabox.width, page.mediabox.height))
    x, y = settings.get("x", 45), settings.get("y", 45)
    if action in ("edit", "sign") and (x >= width or y >= height):
        raise ValueError("The text position must fit within the page.")
    stream = io.BytesIO()
    canvas = Canvas(stream, pagesize=(width, height))
    if action == "watermark":
        canvas.saveState()
        canvas.setFillGray(.55, alpha=.26)
        canvas.translate(width / 2, height / 2)
        canvas.rotate(35)
        canvas.setFont("Helvetica-Bold", min(settings["font_size"], width / 8))
        canvas.drawCentredString(0, 0, settings["text"])
        canvas.restoreState()
    elif action == "page-numbers":
        canvas.setFont("Helvetica", settings["font_size"])
        canvas.drawCentredString(width / 2, 24, str(settings["start"] + page_index))
    else:
        canvas.setFont("Helvetica-Oblique" if action == "sign" else "Helvetica", settings["font_size"])
        canvas.setFillColorRGB(.12, .19, .35)
        canvas.drawString(x, height - y, settings["text"])
    canvas.save()
    stream.seek(0)
    page.merge_translated_page(PdfReader(stream).pages[0], float(page.mediabox.left), float(page.mediabox.bottom))


def transform(action):
    def execute(sources, formats, output, settings, target):
        password = settings["password"] if action == "unlock" else None
        reader = load(sources[0], password)
        writer = PdfWriter()
        pages = range(len(reader.pages))
        if action in ("extract", "organize", "remove"):
            selection = select_pages(settings, len(reader.pages))
            pages = [i for i in pages if i not in set(selection)] if action == "remove" else selection
        if action == "organize" and (len(pages) != len(reader.pages) or len(set(pages)) != len(pages)):
            raise ValueError("Provide every page exactly once in the desired order.")
        chosen = check_page(settings, len(reader.pages)) if action in ("edit", "sign", "annotate") else None
        for index in pages:
            add_page(writer, reader.pages[index])
            page = writer.pages[-1]
            if action == "rotate":
                page.rotate(int(settings["degrees"]))
            elif action == "compress":
                page.compress_content_streams()
            elif action == "crop":
                page.transfer_rotation_to_content()
                x, y = settings["x"], settings["y"]
                width, height = settings["width"], settings["height"]
                x0, y1 = float(page.mediabox.left), float(page.mediabox.top)
                if x + width > float(page.mediabox.width) or y + height > float(page.mediabox.height):
                    raise ValueError("The crop rectangle must fit within every page.")
                page.cropbox = RectangleObject((x0 + x, y1 - y - height, x0 + x + width, y1 - y))
            elif action in ("watermark", "page-numbers") or action in ("edit", "sign") and index == chosen:
                overlay(page, action, settings, index)
            elif action == "annotate" and index == chosen:
                page.transfer_rotation_to_content()
                x, y = settings["x"], settings["y"]
                width, height = settings["width"], settings["height"]
                x0, y1 = float(page.mediabox.left), float(page.mediabox.top)
                if x + width > float(page.mediabox.width) or y + height > float(page.mediabox.height):
                    raise ValueError("The annotation rectangle must fit within the page.")
                writer.add_annotation(index, FreeText(
                    text=settings["text"], font="Helvetica", bold=False,
                    font_size=f"{settings['font_size']}pt", font_color="223356",
                    border_color="E7EAF2", background_color="F5F7FF",
                    rect=(x0 + x, y1 - y - height, x0 + x + width, y1 - y)))
        if action == "protect":
            if not 8 <= len(settings["password"].encode("utf-8")) <= 127:
                raise ValueError("Enter a password between 8 and 127 UTF-8 bytes.")
            writer.encrypt(settings["password"], algorithm="AES-256")
        write_pdf(writer, target)
    return execute


def fill(sources, formats, output, settings, target):
    reader = load(sources[0])
    try:
        values = json.loads(settings["fields"])
    except json.JSONDecodeError:
        raise ValueError("Enter a JSON object with PDF field names and values.") from None
    if not isinstance(values, dict) or not values or any(type(value) is not str for value in values.values()):
        raise ValueError("Enter a JSON object containing text values.")
    fields = reader.get_fields() or {}
    if values.keys() - fields.keys():
        raise ValueError("One or more fields are missing from this PDF form.")
    writer = PdfWriter(clone_from=reader)
    remove_actions(writer)
    writer.update_page_form_field_values(None, values, auto_regenerate=False)
    write_pdf(writer, target)


@contextmanager
def rendered(source, selected=None):
    try:
        with pdfium.PdfDocument(source) as document:
            if document.get_formtype() == pdfium_raw.FORMTYPE_ACRO_FORM:
                document.init_forms(pdfium_raw.FPDF_FORMFILLINFO(version=1))
            if selected is None and len(document) > MAX_RENDER_PAGES:
                raise ValueError(f"Rendered PDF operations are limited to {MAX_RENDER_PAGES} pages.")
            indices = selected if selected is not None else range(len(document))
            def pages():
                for idx in indices:
                    with closing(document[idx]) as page:
                        width, height = page.get_size()
                        if not 0 < width <= 20000 or not 0 < height <= 20000:
                            raise ValueError("The PDF contains invalid page dimensions.")
                        scale = min(2, 3000 / max(width, height))
                        with closing(page.render(scale=scale, draw_annots=True)) as bitmap:
                            image = bitmap.to_pil().convert("RGB")
                    yield image, width, height
            yield pages()
    except pdfium.PdfiumError:
        raise ValueError("The PDF could not be rendered.") from None


def raster(action):
    def execute(sources, formats, output, settings, target):
        reader = load(sources[0])
        redact_page = check_page(settings, len(reader.pages)) if action == "redact" else None
        canvas = Canvas(str(target))
        with rendered(sources[0]) as pages:
            for idx, (image, width, height) in enumerate(pages):
                if idx == redact_page:
                    left, top = settings["x"], settings["y"]
                    right, bottom = left + settings["width"], top + settings["height"]
                    if right > width or bottom > height:
                        raise ValueError("The redaction rectangle must fit within the selected page.")
                    sx, sy = image.width / width, image.height / height
                    ImageDraw.Draw(image).rectangle((int(left * sx), int(top * sy),
                                                     int(right * sx + 1), int(bottom * sy + 1)), fill="black")
                canvas.setPageSize((width, height))
                canvas.drawImage(ImageReader(image), 0, 0, width, height)
                canvas.showPage()
        canvas.save()
    return execute


def split(sources, formats, output, settings, target):
    reader = load(sources[0])
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for idx, page in enumerate(reader.pages, 1):
            writer = PdfWriter()
            add_page(writer, page)
            stream = io.BytesIO()
            writer.write(stream)
            archive.writestr(f"page-{idx:03}.pdf", stream.getvalue())


def export_images(sources, formats, output, settings, target):
    reader = load(sources[0])
    to_zip = output == "zip"
    if not to_zip and len(reader.pages) != 1:
        raise ValueError(IMAGE_EXPORT)
    selected = settings.get("format", output)
    format = "JPEG" if selected == "jpg" else "PNG"
    with rendered(sources[0]) as pages:
        if to_zip:
            with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
                for idx, (image, _, _) in enumerate(pages, 1):
                    stream = io.BytesIO()
                    image.save(stream, format=format)
                    archive.writestr(f"page-{idx:03}.{selected}", stream.getvalue())
        else:
            image, _, _ = next(pages)
            image.save(target, format=format)


def preview(sources, formats, output, settings, target):
    load(sources[0])
    with rendered(sources[0], (0,)) as pages:
        image, _, _ = next(pages)
        image.thumbnail((1100, 1500))
        image.save(target, format="PNG")


def to_text(sources, formats, output, settings, target):
    reader = load(sources[0])
    with target.open("w", encoding="utf-8") as handle:
        for page in reader.pages:
            handle.write((page.extract_text() or "") + "\n")


def tools():
    font = number("font_size", "Text size in points", 14, 6, 120)
    description = "PDF crop coordinates start at the top-left corner and are in points. A point is 1/72 inch."
    overlay_limit = "Text is added as an overlay using a Latin-script font. Existing text remains in place."
    return (
        Tool("merge-pdf", "Merge PDF", "Combine multiple PDFs in the selected order.", "PDF", PDF, PDF,
             combine, multiple=True, limitations="Interactive annotations and attachments are discarded."),
        Tool("split-pdf", "Split PDF", "Download each page as a separate PDF inside a ZIP.", "PDF", PDF, ("zip",), split),
        Tool("compress-pdf", "Compress PDF", "Compress PDF page-content streams without rasterizing pages.", "PDF", PDF, PDF,
             transform("compress"), limitations="Already optimized PDFs may not become smaller. Interactive annotations are discarded."),
        Tool("rotate-pdf", "Rotate PDF", "Rotate all pages clockwise by the selected angle.", "PDF", PDF, PDF, transform("rotate"),
             (choice("degrees", "Clockwise rotation", ("90", "180", "270"), "90"),)),
        Tool("organize-pdf", "Organize PDF", "Set a new order for all pages in a PDF.", "PDF", PDF, PDF, transform("organize"),
             (PAGE_RANGE,), instructions="Enter every page exactly once in the desired order."),
        Tool("remove-pdf-pages", "Remove PDF pages", "Remove the pages you select.", "PDF", PDF, PDF, transform("remove"), (PAGE_RANGE,)),
        Tool("extract-pdf-pages", "Extract PDF pages", "Save the selected pages in the supplied order.", "PDF", PDF, PDF,
             transform("extract"), (PAGE_RANGE,)),
        Tool("crop-pdf", "Crop PDF", "Set a visible rectangle on every page.", "PDF", PDF, PDF, transform("crop"), (*POSITION, *DIMENSIONS),
             limitations="Cropping changes visibility and leaves underlying content intact.", instructions=description),
        Tool("repair-pdf", "Repair PDF", "Rebuild a PDF whose pages are still readable.", "PDF", PDF, PDF, transform("repair"),
             limitations="Recoverable page structure only. Interactive annotations and attachments are discarded."),
        Tool("number-pdf-pages", "Add PDF page numbers", "Add consecutive numbers to page footers.", "PDF", PDF, PDF,
             transform("page-numbers"), (number("start", "Start numbering at", 1, 1, 9999), font)),
        Tool("watermark-pdf", "Add PDF watermark", "Add a diagonal text watermark to every page.", "PDF", PDF, PDF,
             transform("watermark"), (text("text", "Watermark", required=True), font), limitations=overlay_limit),
        Tool("edit-pdf", "Edit PDF", "Add text at a position on a PDF page.", "PDF", PDF, PDF, transform("edit"),
             (PAGE_NUMBER, *POSITION, text("text", "Text to add", required=True), font), limitations=overlay_limit),
        Tool("annotate-pdf", "Annotate PDF", "Add a text note to a selected rectangle.", "PDF", PDF, PDF, transform("annotate"),
             (PAGE_NUMBER, *POSITION, *DIMENSIONS, text("text", "Annotation", required=True), font)),
        Tool("sign-pdf", "Add a PDF signature", "Place a typed signature on the selected page.", "PDF", PDF, PDF,
             transform("sign"), (PAGE_NUMBER, *POSITION, text("text", "Signer name", required=True), font),
             limitations="Adds a visible typed signature. Certificate-based signing is unavailable."),
        Tool("fill-pdf-form", "Fill PDF form", "Set named fields in a standard PDF form.", "PDF", PDF, PDF, fill,
             (text("fields", "Field values as JSON", required=True, placeholder='{"Name":"Alex"}'),),
             limitations="Standard AcroForm text values only. XFA forms are unsupported."),
        Tool("protect-pdf", "Protect PDF", "Encrypt the output PDF with an AES-256 password.", "PDF", PDF, PDF,
             transform("protect"), (PASSWORD,), limitations="Interactive annotations and attachments are discarded."),
        Tool("unlock-pdf", "Unlock PDF", "Remove the PDF password with authorized access.", "PDF", PDF, PDF,
             transform("unlock"), (PASSWORD,), limitations="Interactive annotations and attachments are discarded."),
        Tool("redact-pdf", "Redact PDF", "Permanently burn a black redaction rectangle into a rebuilt PDF.", "PDF", PDF, PDF, raster("redact"),
             (PAGE_NUMBER, *POSITION, *DIMENSIONS), limitations=LOSS_OF_TEXT,
             instructions="Set one rectangle using points from the top-left. Verify the output and repeat for additional regions."),
        Tool("flatten-pdf", "Flatten PDF", "Bake visible page elements into a static PDF.", "PDF", PDF, PDF, raster("flatten"),
             limitations=LOSS_OF_TEXT),
        Tool("pdf-to-jpg", "PDF to JPG", "Render each PDF page as a JPG image.", "PDF", PDF, ("zip", "jpg"), export_images,
             (choice("format", "ZIP image format", ("jpg",), "jpg"),), limitations=IMAGE_EXPORT),
        Tool("pdf-to-png", "PDF to PNG", "Render each PDF page as a PNG image.", "PDF", PDF, ("zip", "png"), export_images,
             (choice("format", "ZIP image format", ("png",), "png"),), limitations=IMAGE_EXPORT),
        Tool("preview-pdf", "Preview PDF", "Render the first page of a PDF as a PNG.", "PDF", PDF, ("png",), preview),
        Tool("pdf-to-text", "PDF to TXT", "Extract searchable text from a PDF.", "PDF", PDF, ("txt",), to_text,
             limitations="Scans without a text layer require OCR. Layout and formatting are discarded."),
    )
