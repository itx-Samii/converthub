import tempfile
import unittest
from pathlib import Path

from backend import engines


class ExtraFormatsTest(unittest.TestCase):
    def test_rtf_detect_and_preserve_readable_text(self):
        with tempfile.TemporaryDirectory() as base:
            source = Path(base) / "upload"
            source.write_bytes(br"{\rtf1\ansi Hello \b ConvertHub\b0 .}")
            self.assertEqual(engines.detect(source, "renamed.bin"), "rtf")
            target = Path(base) / "output.txt"
            engines.convert("convert", [source], ["rtf"], "txt", {}, target)
            self.assertIn("Hello ConvertHub.", target.read_text())

    def test_heif_and_heic_decode_same_primary_image(self):
        from backend.engine_extra import installed
        if not installed("pillow_heif"):
            self.skipTest("pillow-heif unavailable")
        from PIL import Image
        from pillow_heif import from_pillow

        with tempfile.TemporaryDirectory() as base:
            path = Path(base)
            source = path / "image.heic"
            from_pillow(Image.new("RGB", (48, 32), "#346782")).save(source)
            content = source.read_bytes()
            self.assertEqual(content[4:8], b"ftyp")
            generic = path / "image.heif"
            generic.write_bytes(content[:8] + b"mif1" + content[12:])
            for kind, file in (("heic", source), ("heif", generic)):
                with self.subTest(format=kind):
                    self.assertEqual(engines.detect(file, "neutral.dat"), kind)
                    target = path / f"{kind}.png"
                    engines.convert("convert", [file], [kind], "png", {}, target)
                    with Image.open(target) as image:
                        self.assertEqual(image.size, (48, 32))
                        image.load()

    def test_encrypted_ebook_is_rejected_by_header_check(self):
        from backend.engine_extra import ebook_format

        data = bytearray(140)
        data[60:68] = b"BOOKMOBI"
        data[76:78] = (1).to_bytes(2, "big")
        data[78:82] = (88).to_bytes(4, "big")
        data[100:102] = (2).to_bytes(2, "big")
        data[104:108] = b"MOBI"
        with tempfile.TemporaryDirectory() as base:
            source = Path(base) / "book"
            source.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "DRM-free"):
                ebook_format(source, data)
