"""Prepare browser uploads from the live catalog and parse the saved downloads."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import urlopen

from backend import engines
from test_tool_inventory import OVERRIDES, PREFERRED, ToolInventoryTest


BROWSER_SETTINGS = {
    "resize-image": {"width": 120, "height": 60},
    "resize-video": {"width": 80, "height": 48},
    "trim-audio": {"start": 0.1, "duration": 0.3},
    "trim-video": {"start": 0.1, "duration": 0.3},
    "adjust-volume": {"gain": -6},
    "compress-video": {"video_bitrate": 96},
}


def prepare(root, url, optional):
    with urlopen(f"{url}/api/catalog", timeout=15) as response:
        catalog = json.load(response)["tools"]
    root.mkdir(parents=True, exist_ok=True)
    fixtures = ToolInventoryTest()
    fixtures.work = root
    fixtures.inputs = {}
    fixtures.build_fixtures(catalog)
    formats = {"heic": "image.heic", "doc": "document.doc", "mobi": "book.mobi"}
    for fmt, name in formats.items():
        target = root / name
        shutil.copyfile(optional / name, target)
        fixtures.inputs[fmt] = target

    preferred = PREFERRED | {
        "convert-heif": ("heic", "png"), "legacy-office-to-pdf": ("doc", "pdf"),
        "convert-kindle-ebook": ("mobi", "epub"),
    }
    cases = []
    for tool in catalog:
        tool_id = tool["id"]
        if tool_id in preferred:
            fmt, output = preferred[tool_id]
        else:
            fmt = next(value for value in tool["inputs"] if value in fixtures.inputs)
            output = tool["outputs"][0]
        source = fixtures.inputs[fmt]
        sources = [str(source)]
        if tool_id.startswith("merge-"):
            second = source.with_stem(source.stem + "-second")
            shutil.copyfile(source, second)
            sources.append(str(second))
        settings = OVERRIDES.get(tool_id, {}) | BROWSER_SETTINGS.get(tool_id, {})
        cases.append(dict(id=tool_id, output=output, sources=sources,
                          multiple=tool["multiple"], settings=settings))
    (root / "cases.json").write_text(json.dumps(cases, indent=2))


def prepare_variants(root, optional):
    variants = (
        ("heif", "convert-heif", "image.heif", "png"),
        ("rar", "extract-archive", "archive.rar", "zip"),
        ("7z", "extract-archive", "archive.7z", "zip"),
        ("xls", "legacy-office-to-pdf", "table.xls", "pdf"),
        ("ppt", "legacy-office-to-pdf", "slides.ppt", "pdf"),
        ("rtf", "convert-document", "document.rtf", "txt"),
        ("azw3", "convert-kindle-ebook", "book.azw3", "epub"),
    )
    root.mkdir(parents=True, exist_ok=True)
    cases = [dict(id=fmt + "-input", tool=tool, output=output, sources=[str(optional / name)],
                  multiple=False, settings={}) for fmt, tool, name, output in variants]
    (root / "cases.json").write_text(json.dumps(cases, indent=2))


def verify(root):
    import csv
    from io import BytesIO
    from zipfile import ZipFile
    from PIL import Image
    from pypdf import PdfReader
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation

    failures = []
    cases = json.loads((root / "cases.json").read_text())
    for case in cases:
        tool, fmt = case["id"], case["output"]
        path = root / "downloads" / f"{tool}.{fmt}"
        try:
            engines.validate_output(path, fmt)
            if fmt in engines.engine_images.IMAGE_OUTPUTS:
                with Image.open(path) as image:
                    image.load()
                    if tool == "resize-image":
                        assert image.size == (120, 40)
                    if tool == "crop-image":
                        assert image.size == (40, 40)
                    if tool == "remove-image-background":
                        assert image.getpixel((0, 0))[3] == 0
            elif fmt in engines.engine_media.DEMUXERS:
                streams = engines.engine_media.probe(path, fmt)
                if tool == "remove-video-audio":
                    assert {stream["codec_type"] for stream in streams} == {"video"}
                if tool in {"resize-video", "rotate-video"}:
                    video = next(stream for stream in streams if stream["codec_type"] == "video")
                    expected = (80, 48) if tool == "resize-video" else (96, 160)
                    assert (video["width"], video["height"]) == expected
                if tool in {"trim-audio", "trim-video"}:
                    duration = subprocess.check_output([
                        "ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nokey=1:noprint_wrappers=1", str(path),
                    ], text=True, timeout=10)
                    assert 0.15 <= float(duration) <= 0.55
            elif fmt == "pdf":
                reader = PdfReader(path)
                if tool == "protect-pdf":
                    from test_tool_inventory import FIXTURE_PASSWORD
                    assert reader.is_encrypted and reader.decrypt(FIXTURE_PASSWORD)
                assert len(reader.pages) > 0
                if tool == "merge-pdf":
                    assert len(reader.pages) == 4
                if tool in {"flatten-pdf", "redact-pdf"}:
                    assert not reader.pages[0].extract_text().strip()
                if tool == "rotate-pdf":
                    assert reader.pages[0].rotation == 90
                if tool in {"organize-pdf", "extract-pdf-pages"}:
                    assert "Second page" in reader.pages[0].extract_text()
                if tool in {"remove-pdf-pages", "extract-pdf-pages"}:
                    assert len(reader.pages) == 1
                if tool == "crop-pdf":
                    assert reader.pages[0].cropbox.width < reader.pages[0].mediabox.width
                if tool == "watermark-pdf":
                    assert "Copy" in reader.pages[0].extract_text()
                if tool == "sign-pdf":
                    assert "Example" in reader.pages[0].extract_text()
                if tool == "annotate-pdf":
                    assert any(note.get_object()["/Contents"] == "Review"
                               for note in reader.pages[0]["/Annots"])
                if tool == "ocr-pdf":
                    assert "converthub" in reader.pages[0].extract_text().casefold().replace(" ", "")
                if tool == "fill-pdf-form":
                    assert reader.get_fields()["Name"]["/V"] == "Example"
                if tool == "unlock-pdf":
                    assert not reader.is_encrypted
            elif fmt in {"csv", "tsv"}:
                with path.open(encoding="utf-8-sig", newline="") as stream:
                    rows = list(csv.reader(stream, delimiter="," if fmt == "csv" else "\t", strict=True))
                    assert len(rows) >= 2 and all(len(row) == len(rows[0]) for row in rows)
            elif tool in {"image-ocr", "pdf-ocr-text"}:
                assert "converthub" in path.read_text().casefold().replace(" ", "")
            elif fmt == "docx":
                assert Document(path).paragraphs
            elif fmt == "xlsx":
                with path.open("rb") as stream:
                    book = load_workbook(stream, read_only=True)
                    assert book.sheetnames
                    book.close()
            elif fmt == "pptx":
                assert len(Presentation(path).slides) > 0
            elif fmt == "zip":
                with ZipFile(path) as archive:
                    assert archive.namelist()
                    if tool == "split-pdf":
                        assert len(archive.namelist()) == 2
                        for member in archive.namelist():
                            assert len(PdfReader(BytesIO(archive.read(member))).pages) == 1
                    if tool == "presentation-to-images":
                        assert len(archive.namelist()) == 1
                        with Image.open(BytesIO(archive.read(archive.namelist()[0]))) as slide:
                            assert slide.format == "PNG"
                            slide.load()
        except Exception as exc:
            failures.append(tool)
            print(f"FAIL output {tool}: {exc}")
    print(f"Parsed {len(cases) - len(failures)}/{len(cases)} downloaded artifacts.")
    return bool(failures)


if __name__ == "__main__":
    action, directory, *args = sys.argv[1:]
    root = Path(directory).resolve()
    if action == "prepare":
        prepare(root, args[0], Path(args[1]))
    elif action == "variants":
        prepare_variants(root, Path(args[0]).resolve())
    elif action == "verify":
        raise SystemExit(verify(root))
    else:
        raise SystemExit(f"Unknown operation {action}")
