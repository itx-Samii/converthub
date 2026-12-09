"""Upload real extra-format fixtures and parse the files downloaded through Caddy."""
from io import BytesIO
from pathlib import Path
import sys
from urllib.error import HTTPError
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfReader

from compose_smoke import request, run_conversion, upload

TEXT = "ConvertHub legacy format fixture"
CASES = (
    ("image.heic", "png"), ("image.heif", "png"), ("archive.rar", "zip"),
    ("archive.7z", "zip"), ("document.doc", "pdf"), ("table.xls", "pdf"),
    ("slides.ppt", "pdf"), ("document.rtf", "txt"), ("book.mobi", "epub"),
    ("book.azw3", "epub"),
)


def check(format, fixture, data):
    if format == "png":
        with Image.open(BytesIO(data)) as image:
            image.load()
            assert image.format == "PNG" and image.size == (48, 32)
    elif format == "pdf":
        pages = PdfReader(BytesIO(data)).pages
        assert TEXT in " ".join(" ".join(page.extract_text().split()) for page in pages)
    elif format == "txt":
        assert TEXT in data.decode()
    else:
        with ZipFile(BytesIO(data)) as archive:
            assert archive.testzip() is None
            if format == "epub":
                assert archive.read("mimetype") == b"application/epub+zip"
                assert any(TEXT.encode() in archive.read(name) for name in archive.namelist()
                           if name.endswith((".html", ".xhtml")))
            elif fixture.suffix == ".7z":
                assert archive.read("readme.txt").decode() == TEXT
            else:
                assert archive.read('helloworld.txt') == b'hello libarchive test suite!\n'


def main(root):
    assert request("/api/health")["status"] == "ok"
    failures = []
    for name, output in CASES:
        fixture = root / name
        source = None
        try:
            source = upload(name, "application/octet-stream", fixture.read_bytes())
            assert source["format"] == fixture.suffix[1:], source
            assert output in source["outputs"], source
            data = run_conversion("convert", source, output, {})
            check(output, fixture, data)
            print(f"PASS {fixture.suffix[1:]} -> {output}", flush=True)
        except Exception as exc:
            detail = exc.read().decode(errors='replace') if isinstance(exc, HTTPError) else str(exc)
            print(f"FAIL {name}: {detail}", flush=True)
            failures.append(name)
        finally:
            if source:
                request("/api/files/" + source["id"], method="DELETE")
    if failures:
        raise SystemExit(f"Failed: {', '.join(failures)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
