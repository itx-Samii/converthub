import io
import re
import shutil
from functools import lru_cache

from pypdf import PdfReader, PdfWriter

from . import engine_images, engine_pdf
from .engine_common import Tool, choice, run_binary


@lru_cache(maxsize=1)
def languages():
    if not shutil.which("tesseract"):
        return ()
    try:
        listing = run_binary("tesseract", ("--list-langs",), "OCR languages could not be inspected.", timeout=5)
    except ValueError:
        return ()
    return tuple(lang for lang in listing.decode().splitlines()
                 if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{1,15}", lang) and lang not in ("osd", "equ"))


def recognize(image, language, output):
    from tempfile import TemporaryDirectory
    from pathlib import Path

    with TemporaryDirectory() as temporary:
        local = Path(temporary)
        path = local / "page.png"
        image.save(path, format="PNG")
        configs = ("pdf",) if output == "pdf" else ()
        return run_binary("tesseract", (path, "stdout", "-l", language, "--dpi", "144", *configs),
                          "OCR could not process this page.", cwd=local, timeout=30)


def image_to_text(sources, formats, output, settings, target):
    image = engine_images.decode(sources[0])
    target.write_bytes(recognize(image, settings["language"], output))


def scan_to_text(sources, formats, output, settings, target):
    if len(engine_pdf.load(sources[0]).pages) > 25:
        raise ValueError("Scanned PDF OCR is limited to 25 pages.")
    with engine_pdf.rendered(sources[0]) as pages, target.open("wb") as handle:
        for image, _, _ in pages:
            handle.write(recognize(image, settings["language"], output) + b"\n")


def scan_to_pdf(sources, formats, output, settings, target):
    if len(engine_pdf.load(sources[0]).pages) > 25:
        raise ValueError("Scanned PDF OCR is limited to 25 pages.")
    writer = PdfWriter()
    with engine_pdf.rendered(sources[0]) as pages:
        for image, width, _ in pages:
            data = recognize(image, settings["language"], output)
            page = PdfReader(io.BytesIO(data)).pages[0]
            page.scale_by(width / float(page.mediabox.width))
            engine_pdf.add_page(writer, page)
    engine_pdf.write_pdf(writer, target)


def tools():
    installed = languages()
    if not installed:
        return ()
    setting = (choice("language", "OCR language", installed, "eng" if "eng" in installed else installed[0]),)
    return (
        Tool("image-ocr", "Image OCR", "Recognize text in an image using installed language packs.", "OCR",
             engine_images.IMAGE_INPUTS, ("txt",), image_to_text, setting),
        Tool("pdf-ocr-text", "Scanned PDF to text", "Recognize text on the pages of a scanned PDF.", "OCR",
             ("pdf",), ("txt",), scan_to_text, setting, limitations="Up to 25 pages. Formatting is discarded."),
        Tool("ocr-pdf", "Make PDF searchable", "Add a searchable OCR layer to rendered pages.", "OCR",
             ("pdf",), ("pdf",), scan_to_pdf, setting,
             limitations="Up to 25 pages. Rendering discards original links, form fields and selectable text."),
    )
