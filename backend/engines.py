import csv
import re
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from functools import lru_cache
from pathlib import Path

from . import engine_extra, engine_archives, engine_data, engine_images, engine_libreoffice, engine_media, engine_ocr, engine_office, engine_pdf, engine_svg
from .engine_common import Tool, bounded_settings, read_text

ALIASES = {"jpeg": "jpg", "tif": "tiff", "htm": "html", "markdown": "md", "yml": "yaml",
           "aif": "aiff", "mpg": "mpeg", "tgz": "gz", "b64": "base64"}
FIRST_CHUNK = 8192


def alias(format):
    return ALIASES.get(format, format)


def _image_signature(head):
    return (head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a",
                            b"II*\x00", b"MM\x00*", b"BM", b"\x00\x00\x01\x00")) or
            head.startswith(b"RIFF") and head[8:12] == b"WEBP" or
            head[4:8] == b"ftyp" and any(x in head[8:40] for x in (b"avif", b"avis")))


def detect(path: Path, filename: str) -> str:
    path = Path(path)
    suffix = alias(Path(filename.lower()).suffix.lstrip("."))
    with path.open("rb") as handle:
        head = handle.read(FIRST_CHUNK)
    if not head:
        raise ValueError("Empty files cannot be converted.")
    if head.startswith(engine_extra.OLE_SIGNATURE):
        if not engine_libreoffice.available():
            raise ValueError("Enable LibreOffice to convert legacy Office files.")
        return engine_extra.office_format(path)
    if head.lstrip().startswith(b"{\\rtf"):
        if not engine_extra.installed("striprtf"):
            raise ValueError("RTF text processing is unavailable.")
        engine_extra.rtf_text(path)
        return "rtf"
    if head[60:68] == b"BOOKMOBI":
        if not engine_extra.tools():
            raise ValueError("Calibre eBook conversion is unavailable.")
        return engine_extra.ebook_format(path, head)
    if archive_format := engine_archives.extra_signature(head):
        with engine_archives.archive_entries(path, archive_format):
            return archive_format
    if head.startswith(b"%PDF-"):
        engine_pdf.load(path, allow_locked=True)
        return "pdf"
    if _image_signature(head):
        return engine_images.decode(path, verify=True)
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        format = engine_office.zip_format(path)
        if format != "zip":
            engine_office.checked_package(path, format)
        return format
    if head.startswith(b"\x1f\x8b\x08"):
        return "gz"
    if head.startswith(b"BZh"):
        return "bz2"
    if head.startswith(b"\xfd7zXZ\x00"):
        return "xz"
    if head[257:262] == b"ustar" or suffix == "tar" and len(head) >= 512 and not any(head[:512]):
        try:
            with tarfile.open(path, mode="r:") as archive:
                archive.next()
        except tarfile.TarError:
            raise ValueError("The TAR archive is unreadable.") from None
        return "tar"
    if format := engine_extra.heif_format(head):
        engine_extra.heif_image(path)
        return format
    if format := engine_media.identify(head, suffix):
        if not engine_media.available():
            raise ValueError("Media conversion is unavailable on this worker.")
        return engine_media.detect(path, format)

    beginning_svg = head.decode("utf-8-sig", "ignore").lstrip()
    if beginning_svg.startswith("<") and engine_svg.is_svg(beginning_svg):
        if not engine_svg.available():
            raise ValueError("SVG rasterization is unavailable on this worker.")
        engine_svg.validated_xml(path)
        return "svg"

    known_binary = set(engine_images.IMAGE_INPUTS) | set(engine_media.DEMUXERS) | set(engine_archives.ARCHIVES) | {
        "pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "epub", "avif",
    }
    if suffix in known_binary:
        raise ValueError("The file does not contain a readable signature for its supplied format.")
    if suffix in ("doc", "xls", "ppt", "rar", "7z", "mobi", "azw3", "rtf", "svg", "heic", "heif"):
        raise ValueError("This file format does not have an installed, supported conversion engine.")
    if suffix in engine_data.FORMATS and head.startswith((b"\xff\xfe", b"\xfe\xff")):
        data = read_text(path, encoding="utf-16")
    else:
        try:
            data = read_text(path)
        except ValueError:
            if suffix not in ("csv", "tsv"):
                raise
            data = read_text(path, encoding="latin-1")
    beginning = data.lstrip()
    if not beginning:
        raise ValueError("The file does not contain content.")
    if re.match(r"(?i)^(?:<!doctype\s+html\b|<html\b|<head\b|<body\b)", beginning):
        return "html"
    if suffix == "html" and re.match(r"(?i)^<(?:p|div|h[1-6]|main|section|article|ul|table)(?:\s|>)", beginning):
        return "html"
    if beginning.startswith(("{", "[")) and suffix not in ("md", "yaml"):
        engine_data.read_data(data, "json")
        return "json"
    if beginning.startswith("<") and suffix not in ("txt", "md"):
        parsed = engine_data.read_data(data, "xml")
        if parsed["tag"].split("}")[-1] == "FictionBook":
            return "fb2"
        return "xml"
    if suffix in ("csv", "tsv"):
        delimiters = ("\t",) if suffix == "tsv" else (",", ";", "|")
        for delimiter in delimiters:
            try:
                engine_data.read_csv(data, delimiter)
                return suffix
            except (ValueError, csv.Error):
                continue
        raise ValueError("The delimited file does not have a valid header and consistent rows.")
    if suffix in engine_data.FORMATS:
        engine_data.read_data(data, suffix)
        return suffix
    if suffix == "md":
        return "md"
    return "txt"


@lru_cache(maxsize=1)
def _registered():
    core = (*engine_pdf.tools(), *engine_images.tools(), *engine_media.tools(),
            *engine_data.tools(), *engine_office.tools(), *engine_libreoffice.tools(), *engine_ocr.tools(), *engine_extra.tools())
    inputs = tuple(sorted(set(fmt for tool in core for fmt in tool.inputs) | set(engine_archives.ARCHIVE_INPUTS)))
    return {tool.id: tool for tool in (*core, *engine_archives.tools(inputs))}


@lru_cache(maxsize=1)
def _routes():
    routes = {}
    for tool_id in (
        "convert-image", "convert-heif", "images-to-pdf", "convert-audio", "convert-video", "video-to-audio",
        "video-to-gif", "convert-data", "office-layout-to-pdf", "legacy-office-to-pdf", "convert-kindle-ebook", "convert-document", "convert-spreadsheet", "extract-slides",
        "powerpoint-to-pdf", "pdf-to-text", "convert-ebook", "pdf-to-jpg", "pdf-to-png",
        "pdf-to-word", "pdf-to-excel", "pdf-to-powerpoint", "convert-archive",
    ):
        tool = _registered().get(tool_id)
        if tool is None:
            continue
        for input in tool.inputs:
            for output in tool.outputs:
                if input == output or output == "zip" and tool_id in ("pdf-to-jpg", "pdf-to-png"):
                    continue
                routes.setdefault((input, output), tool)
    return routes


def route_tool(input: str, output: str) -> str | None:
    tool = _routes().get((alias(input), alias(output)))
    return tool.id if tool else None


def compatible(format: str) -> list[str]:
    return sorted(output for input, output in _routes() if input == alias(format))


def _universal():
    pairs = list(_routes())
    return Tool("convert", "Universal file converter", "Convert a detected file to a compatible output format.",
                "Universal", tuple(sorted({key[0] for key in pairs})), tuple(sorted({key[1] for key in pairs})),
                lambda *args: None, (engine_images.QUALITY,),
                instructions="Upload a file and choose from the formats available for that file.")


def catalog() -> list[dict]:
    return [_universal().public(), *(tool.public() for tool in _registered().values())]


def validate(tool_id, formats, output, settings):
    if not isinstance(formats, (tuple, list)) or not 1 <= len(formats) <= 20:
        raise ValueError("Select between 1 and 20 files.")
    if not isinstance(output, str) or not all(isinstance(fmt, str) for fmt in formats):
        raise ValueError("Choose valid input and output formats.")
    formats = tuple(map(alias, formats))
    output = alias(output)
    if tool_id == "convert":
        if len(formats) != 1 or (formats[0], output) not in _routes():
            raise ValueError("This input and output format combination is unsupported.")
        return bounded_settings(_universal().settings, settings)
    tool = _registered().get(tool_id)
    if tool is None:
        raise ValueError("This tool is currently unavailable.")
    if len(formats) > 1 and not tool.multiple:
        raise ValueError("This operation requires one source file.")
    if len(formats) < 2 and tool_id.startswith("merge-"):
        raise ValueError("Add at least two files to merge.")
    if any(format not in tool.inputs for format in formats) or output not in tool.outputs:
        raise ValueError("The supplied file or selected output is incompatible with this tool.")
    return bounded_settings(tool.settings, settings)


def convert(tool_id: str, sources: list[Path], formats: list[str], output: str, settings: dict, target: Path):
    if len(sources) != len(formats):
        raise ValueError("The sources do not match their detected formats.")
    sources = [Path(source) for source in sources]
    target = Path(target)
    if target.exists() and any(source.resolve() == target.resolve() for source in sources):
        raise ValueError("The output location must be separate from the source.")
    validated = validate(tool_id, formats, output, settings)
    formats = list(map(alias, formats))
    output = alias(output)
    if tool_id == "convert":
        tool = _routes()[formats[0], output]
        defaults = {setting["name"]: setting["default"] for setting in tool.settings if "default" in setting}
        validated = {**defaults, **{key: value for key, value in validated.items() if key in defaults}}
    else:
        tool = _registered()[tool_id]
    try:
        tool.action(sources, formats, output, validated, target)
        validate_output(target, output)
    except ValueError:
        target.unlink(missing_ok=True)
        raise
    except (OSError, UnicodeError, KeyError, TypeError, RuntimeError, ET.ParseError, csv.Error, zipfile.BadZipFile) as error:
        target.unlink(missing_ok=True)
        raise ValueError("The source could not be processed with these settings.") from error


def validate_output(path, format):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError("This conversion did not produce a file with readable content.")
    if format == "pdf":
        engine_pdf.load(path, allow_locked=True)
    elif format in engine_images.IMAGE_OUTPUTS:
        if engine_images.decode(path, verify=True) != format:
            raise ValueError("The resulting image format did not match the selected format.")
    elif format in engine_media.DEMUXERS:
        engine_media.probe(path, format)
    elif format in ("docx", "pptx", "xlsx", "epub", "zip"):
        if engine_office.zip_format(path) != format:
            raise ValueError("The resulting package did not match the selected format.")
        with zipfile.ZipFile(path) as archive:
            if archive.testzip():
                raise ValueError("The generated archive contains a corrupt member.")
    elif format in ("tar", "gz", "bz2", "xz"):
        with tarfile.open(path, "r:*") as archive:
            if len(archive.getmembers()) > engine_archives.MAX_ENTRIES:
                raise ValueError("The resulting archive exceeded the file limit.")
    elif format in engine_data.FORMATS:
        # Output CSV may use a non-default delimiter. The writer already checks cell shape.
        if format not in ("csv", "tsv"):
            engine_data.read_data(read_text(path, limit=32 * 1024 * 1024), format)
    elif format in ("txt", "md", "html", "fb2"):
        read_text(path, limit=32 * 1024 * 1024)
