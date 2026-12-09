"""Generate synthetic inputs with real encoders inside the Compose worker image."""
import binascii
import hashlib
import os
from pathlib import Path
import subprocess
import sys

from docx import Document
from openpyxl import Workbook
from PIL import Image
from pillow_heif import from_pillow
from pptx import Presentation

from backend.engine_office import write_epub


def command(*args):
    subprocess.run(args, check=True, timeout=90, stdout=subprocess.DEVNULL)


def main(folder, rar_uu=None):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    if rar_uu:
        encoded = Path(rar_uu).read_bytes()
        if hashlib.sha256(encoded).hexdigest() != 'ec73ba623a8e8eee4909dcdf45f0526ff9adc1d856d054ce742e6c1ba1fb5fa8':
            raise ValueError('The RAR5 fixture did not match the upstream test vector.')
        lines = encoded.splitlines()
        if not lines[0].startswith(b'begin ') or lines[-1] != b'end':
            raise ValueError('Expected the upstream uuencoded RAR fixture.')
        (folder / 'archive.rar').write_bytes(b''.join(binascii.a2b_uu(line) for line in lines[1:-1]))
    os.chdir(folder)
    text = "ConvertHub legacy format fixture"
    heic = from_pillow(Image.new("RGB", (48, 32), "#346782"))
    heic.save("image.heic")
    content = Path("image.heic").read_bytes()
    assert content[4:8] == b"ftyp" and b"mif1" in content[:40]
    Path("image.heif").write_bytes(content[:8] + b"mif1" + content[12:])

    doc = Document()
    doc.add_paragraph(text)
    doc.save("document.docx")
    sheet = Workbook()
    sheet.active.append([text])
    sheet.save("table.xlsx")
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[0])
    slide.shapes.title.text = text
    slides.save("slides.pptx")
    for source, filter_name in (("document.docx", "doc:MS Word 97"),
                                ("table.xlsx", "xls:MS Excel 97"),
                                ("slides.pptx", "ppt:MS PowerPoint 97")):
        command("soffice", f"-env:UserInstallation={(folder / 'lo').as_uri()}",
                "--headless", "--convert-to", filter_name, "--outdir", folder, source)
    Path("document.rtf").write_bytes(br"{\rtf1\ansi ConvertHub legacy format fixture}")
    write_epub([text], Path("book.epub"))
    for format in ("mobi", "azw3"):
        command("ebook-convert", "book.epub", f"book.{format}")
    Path("readme.txt").write_text(text)
    command("7z", "a", "archive.7z", "readme.txt")


if __name__ == "__main__":
    main(*sys.argv[1:])
