import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave
import zipfile
from pathlib import Path

from PIL import Image


@unittest.skipUnless(importlib.util.find_spec("backend"), "backend package required")
class EngineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.temp = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)
        from backend import engines
        self.engines = engines

    def file(self, name, data):
        path = self.temp / name
        path.write_bytes(data)
        return path

    def run_tool(self, tool, sources, output, **settings):
        target = self.temp / f"output.{output}"
        self.engines.convert(tool, sources, [self.engines.detect(p, p.name) for p in sources],
                             output, settings, target)
        return target

    def test_image_content_controls_compatibility(self):
        disguise = self.temp / "photo.txt"
        Image.new("RGBA", (25, 20), (54, 80, 13, 50)).save(disguise, "PNG")
        self.assertEqual("png", self.engines.detect(disguise, disguise.name))
        self.assertIn("jpg", self.engines.compatible("png"))
        self.assertNotIn("mp3", self.engines.compatible("png"))
        output = self.run_tool("convert", [disguise], "jpg", quality=85)
        with Image.open(output) as image:
            self.assertEqual((25, 20), image.size)
            self.assertEqual("JPEG", image.format)

    def test_image_resize_validates_options_and_pixels(self):
        source = self.temp / "photo.png"
        Image.new("RGB", (25, 20)).save(source)
        output = self.run_tool("resize-image", [source], "png", width=10, height=10)
        with Image.open(output) as image:
            self.assertEqual((10, 8), image.size)
        with self.assertRaises(ValueError):
            self.run_tool("resize-image", [source], "png", width=-4)

    def test_data_conversion_round_trips_records(self):
        output = self.run_tool("convert", [self.file("data.csv", b"name,count\nPear,2\n")], "json")
        self.assertEqual([{"name": "Pear", "count": "2"}], json.loads(output.read_text()))
        output = self.run_tool("convert", [output], "tsv")
        self.assertEqual("name\tcount\nPear\t2\n", output.read_text())

    def test_archive_conversion_preserves_content(self):
        source = self.temp / "archive.zip"
        with zipfile.ZipFile(source, "w") as archive:
            archive.writestr("folder/note.txt", "Hello")
        output = self.run_tool("convert", [source], "tar")
        import tarfile
        with tarfile.open(output) as archive:
            self.assertEqual(b"Hello", archive.extractfile("folder/note.txt").read())
        extract = self.run_tool("extract-archive", [output], "zip")
        with zipfile.ZipFile(extract) as archive:
            self.assertEqual(b"Hello", archive.read("folder/note.txt"))

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice required")
    def test_libreoffice_preserves_styled_document_layout(self):
        from docx import Document
        from docx.shared import Pt
        from pypdf import PdfReader
        source = self.temp / "layout.docx"
        document = Document()
        document.sections[0].page_width = Pt(420)
        heading = document.add_paragraph().add_run("Quarterly results")
        heading.bold = True
        document.add_page_break()
        document.add_paragraph("Second page")
        document.save(source)
        with patch.dict(os.environ, {"CONVERTHUB_LIBREOFFICE": "1"}):
            output = self.run_tool("word-to-pdf", [source], "pdf")
        reader = PdfReader(output)
        self.assertEqual(2, len(reader.pages))
        self.assertAlmostEqual(420, float(reader.pages[0].mediabox.width), delta=1)
        self.assertIn("Second page", reader.pages[1].extract_text())

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice required")
    def test_presentation_pdf_and_image_export_preserve_slide_render(self):
        from pptx import Presentation
        from pptx.util import Inches
        from pypdf import PdfReader
        source = self.temp / "layout.pptx"
        presentation = Presentation()
        presentation.slide_width = Inches(8)
        slide = presentation.slides.add_slide(presentation.slide_layouts[0])
        slide.shapes.title.text = "Annual Review"
        presentation.save(source)
        with patch.dict(os.environ, {"CONVERTHUB_LIBREOFFICE": "1"}):
            from backend.engines import _registered, _routes
            _registered.cache_clear()
            _routes.cache_clear()
            self.addCleanup(_registered.cache_clear)
            self.addCleanup(_routes.cache_clear)
            output = self.run_tool("powerpoint-to-pdf", [source], "pdf")
            reader = PdfReader(output)
            self.assertAlmostEqual(576, float(reader.pages[0].mediabox.width), delta=1)
            self.assertIn("Annual Review", reader.pages[0].extract_text())
            images = self.run_tool("presentation-to-images", [source], "zip", format="jpg")
        with zipfile.ZipFile(images) as archive, archive.open("page-001.jpg") as file, Image.open(file) as image:
            self.assertEqual("JPEG", image.format)
            self.assertGreater(image.width, 500)

    def test_pdf_can_rebuild_a_readable_ebook(self):
        from reportlab.pdfgen.canvas import Canvas
        source = self.temp / "source.pdf"
        canvas = Canvas(str(source))
        canvas.drawString(72, 720, "A short chapter")
        canvas.save()
        book = self.run_tool("convert-ebook", [source], "epub")
        with zipfile.ZipFile(book) as archive:
            self.assertEqual(b"application/epub+zip", archive.read("mimetype"))
            self.assertIn(b"A short chapter", archive.read("chapter.xhtml"))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_static_vector_rasterizes_with_its_color(self):
        source = self.file("simple.svg", b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="20" height="20" fill="#dd2e2e"/></svg>')
        output = self.run_tool("convert", [source], "png")
        with Image.open(output) as image:
            self.assertEqual((221, 46, 46), image.convert("RGB").getpixel((10, 10)))

    def test_named_binary_with_no_valid_signature_is_rejected(self):
        source = self.file("disguised.png", b"not a PNG")
        with self.assertRaisesRegex(ValueError, "readable signature"):
            self.engines.detect(source, source.name)

    def test_unsupported_binary_is_rejected(self):
        source = self.file("disguised.csv", bytes([0, 255, 16, 0]))
        with self.assertRaises(ValueError):
            self.engines.detect(source, source.name)

    def test_pdf_merge_and_text(self):
        from reportlab.pdfgen import canvas
        from pypdf import PdfReader
        paths = []
        for idx in range(2):
            path = self.temp / f"page-{idx}.pdf"
            pdf = canvas.Canvas(str(path))
            pdf.drawString(72, 720, f"ConvertHub page {idx}")
            pdf.save()
            paths.append(path)
        result = self.run_tool("merge-pdf", paths, "pdf")
        self.assertEqual(2, len(PdfReader(result).pages))
        self.assertIn("ConvertHub page 1", self.run_tool("convert", [result], "txt").read_text())

    def test_pdf_preview_and_redaction_render_real_pixels(self):
        from pypdf import PdfReader
        from reportlab.pdfgen.canvas import Canvas
        source = self.temp / "sensitive.pdf"
        canvas = Canvas(str(source), pagesize=(200, 200))
        canvas.drawString(15, 170, "Private text")
        canvas.save()
        preview = self.run_tool("preview-pdf", [source], "png")
        with Image.open(preview) as image:
            self.assertEqual((400, 400), image.size)
            self.assertEqual((255, 255, 255), image.convert("RGB").getpixel((20, 20)))
        redacted = self.run_tool("redact-pdf", [source], "pdf", page=1, x=5, y=5, width=120, height=45)
        self.assertEqual("", PdfReader(redacted).pages[0].extract_text())
        preview = self.run_tool("preview-pdf", [redacted], "png")
        with Image.open(preview) as image:
            self.assertEqual((0, 0, 0), image.convert("RGB").getpixel((20, 20)))

    def test_sheet_preview_limits_visible_rows_and_preserves_headings(self):
        source = self.file("data.csv", b"City,Country\n" + b"Lahore,Pakistan\n" * 18)
        preview = json.loads(self.run_tool("preview-sheet", [source], "json").read_text())
        self.assertEqual(["City", "Country"], preview["columns"])
        self.assertEqual(["Lahore", "Pakistan"], preview["rows"][0])
        self.assertEqual(12, len(preview["rows"]))
        self.assertTrue(preview["truncated"])

    def test_slide_preview_returns_excerpts(self):
        from pptx import Presentation
        source = self.temp / "sample.pptx"
        slides = Presentation()
        slide = slides.slides.add_slide(slides.slide_layouts[0])
        slide.shapes.title.text = "Results"
        slides.save(source)
        preview = json.loads(self.run_tool("preview-slides", [source], "json").read_text())
        self.assertIn("Results", preview["slides"][0]["text"])

    def test_background_removal_creates_transparency(self):
        source = self.temp / "sample.png"
        image = Image.new("RGBA", (3, 3), "white")
        image.putpixel((1, 1), (0, 64, 128, 128))
        image.save(source)
        output = self.run_tool("remove-image-background", [source], "png", color="#ffffff", tolerance=0)
        with Image.open(output) as image:
            self.assertEqual(0, image.getpixel((0, 0))[3])
            self.assertEqual((0, 64, 128, 128), image.getpixel((1, 1)))

    def test_spreadsheet_output_contains_literal_cells(self):
        from openpyxl import load_workbook
        output = self.run_tool("convert", [self.file("data.csv", b"City,Formula\nLahore,=1+1\n")], "xlsx")
        workbook = load_workbook(output)
        self.addCleanup(workbook.close)
        self.assertEqual("Lahore", workbook.active["A2"].value)
        self.assertEqual("s", workbook.active["B2"].data_type)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
    def test_ffmpeg_audio_output_has_real_stream(self):
        source = self.temp / "tone.wav"
        with wave.open(str(source), "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(8000))
        output = self.run_tool("convert", [source], "mp3")
        result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output)],
                                capture_output=True, check=True)
        self.assertEqual("mp3", json.loads(result.stdout)["streams"][0]["codec_name"])


if __name__ == "__main__":
    unittest.main()
