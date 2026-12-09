from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table, TableStyle

from backend import engines


FIXTURE_PASSWORD = "inventory-test-password"


PREFERRED = {
    "convert": ("png", "jpg"),
    "convert-data": ("json", "csv"),
    "convert-document": ("docx", "txt"),
    "convert-ebook": ("txt", "epub"),
    "convert-image": ("png", "jpg"),
    "convert-spreadsheet": ("xlsx", "csv"),
    "convert-archive": ("zip", "tar"),
    "create-archive": ("txt", "zip"),
    "unlock-pdf": ("encrypted_pdf", "pdf"),
    "pdf-ocr-text": ("scanned_pdf", "txt"),
    "ocr-pdf": ("scanned_pdf", "pdf"),
}
OVERRIDES = {
    "annotate-pdf": {"text": "Review"},
    "crop-image": {"width": 40, "height": 40},
    "edit-pdf": {"text": "Edit"},
    "extract-pdf-pages": {"pages": "2"},
    "fill-pdf-form": {"fields": '{"Name":"Example"}'},
    "organize-pdf": {"pages": "2,1"},
    "protect-pdf": {"password": FIXTURE_PASSWORD},
    "remove-pdf-pages": {"pages": "2"},
    "sign-pdf": {"text": "Example"},
    "unlock-pdf": {"password": FIXTURE_PASSWORD},
    "watermark-pdf": {"text": "Copy"},
}


class ToolInventoryTest(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(TemporaryDirectory())
        self.work = Path(workspace)
        self.inputs = {}

    def source(self, name, variant=None):
        path = self.work / name
        self.inputs[variant or path.suffix[1:]] = path
        return path

    def build_fixtures(self, catalog):
        pdf = self.source("document.pdf")
        canvas = Canvas(str(pdf), pagesize=(432, 432))
        canvas.drawString(40, 390, "ConvertHub document")
        table = Table([["Item", "Price"], ["Paper", "12"], ["Ink", "8"]], colWidths=(90, 80))
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
        table.wrapOn(canvas, 300, 100)
        table.drawOn(canvas, 40, 250)
        canvas.acroForm.textfield(name="Name", x=40, y=160, width=120, height=20)
        canvas.showPage()
        canvas.drawString(40, 390, "Second page")
        canvas.save()

        locked = PdfWriter(clone_from=PdfReader(pdf))
        locked.encrypt(FIXTURE_PASSWORD, algorithm="AES-256")
        locked.write(self.source("locked.pdf", "encrypted_pdf"))

        image = Image.new("RGB", (360, 120), "white")
        ImageDraw.Draw(image).text((20, 25), "ConvertHub", font=ImageFont.load_default(size=45), fill="black")
        image.save(self.source("image.png"))
        if any(tool["category"] == "OCR" for tool in catalog):
            image.save(self.source("scanned.pdf", "scanned_pdf"), format="PDF")

        doc = Document()
        doc.add_heading("ConvertHub document", 1)
        doc.add_paragraph("Content survives a real document conversion.")
        doc.save(self.source("document.docx"))

        workbook = Workbook()
        workbook.active.append(["City", "Total"])
        workbook.active.append(["Karachi", 12])
        workbook.save(self.source("data.xlsx"))

        presentation = Presentation()
        slide = presentation.slides.add_slide(presentation.slide_layouts[0])
        slide.shapes.title.text = "ConvertHub slides"
        presentation.save(self.source("slides.pptx"))

        self.source("data.json").write_text('[{"item":"paper","quantity":2}]')
        self.source("table.csv").write_text("item,quantity\npaper,2\n")
        self.source("page.html").write_text("<!doctype html><html><p>ConvertHub</p></html>")
        self.source("book.txt").write_text("ConvertHub eBook\n\nOriginal sample paragraph.")
        with ZipFile(self.source("archive.zip"), "w") as archive:
            archive.writestr("sample.txt", "Archive files are real.")

        if shutil.which("ffmpeg") and any(tool["category"] == "Video" for tool in catalog):
            self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=0.7",
                        "-c:a", "pcm_s16le", self.source("tone.wav"))
            self.ffmpeg("-f", "lavfi", "-i", "color=c=teal:s=160x96:d=0.7",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=0.7",
                        "-shortest", "-c:v", "mpeg4", "-c:a", "aac", self.source("clip.mp4"))
        elif shutil.which("ffmpeg") and any(tool["category"] == "Audio" for tool in catalog):
            self.ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=0.7",
                        "-c:a", "pcm_s16le", self.source("tone.wav"))

    def ffmpeg(self, *arguments):
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", *map(str, arguments)],
                       check=True, capture_output=True, timeout=20)

    def test_every_enabled_tool_produces_a_parseable_artifact(self):
        tools = engines.catalog()
        self.build_fixtures(tools)
        # The additional format smoke generates and checks these optional fixtures through Compose.
        compose_fixture_tools = {"convert-heif", "legacy-office-to-pdf", "convert-kindle-ebook"}
        checked = 0
        for tool in tools:
            tool_id = tool["id"]
            if tool_id in compose_fixture_tools:
                continue
            with self.subTest(tool=tool_id):
                if tool_id in PREFERRED:
                    format, output = PREFERRED[tool_id]
                else:
                    format = next(value for value in tool["inputs"] if value in self.inputs)
                    output = tool["outputs"][0]
                source = self.inputs[format]
                detected = engines.detect(source, source.name)
                count = 2 if tool_id.startswith("merge-") else 1
                target = self.work / f"{tool_id}.{output}"
                engines.convert(tool_id, [source] * count, [detected] * count, output,
                                OVERRIDES.get(tool_id, {}), target)
                self.assertGreater(target.stat().st_size, 0)
                engines.validate_output(target, output)
                checked += 1
        print(f"Processed a real fixture through each of {checked} core tools.")
