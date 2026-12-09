"""Content detection and conversion for legacy Office, RTF, HEIF and Kindle files."""
import importlib.util
import re
import shutil

from .engine_common import Tool, run_binary

OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
OFFICE_STREAMS = {"worddocument": "doc", "workbook": "xls", "book": "xls",
                  "powerpoint document": "ppt"}
ACTIVE_OLE = {"vba", "macros", "_vba_project", "_vba_project_cur", "objectpool",
              "ole10native", "encryptedpackage", "encryptioninfo", "activex"}


def installed(module):
    return importlib.util.find_spec(module) is not None


def office_format(path):
    if not installed("olefile"):
        raise ValueError("Legacy Office inspection is unavailable.")
    import olefile

    try:
        with olefile.OleFileIO(path, raise_defects=olefile.DEFECT_INCORRECT) as document:
            streams = document.listdir(streams=True, storages=True)
            names = {part.casefold().lstrip("\x01") for stream in streams for part in stream}
            if names & ACTIVE_OLE:
                raise ValueError("Encrypted documents, macros and embedded objects are unsupported.")
            formats = {OFFICE_STREAMS[name] for name in names & OFFICE_STREAMS.keys()}
            if len(formats) != 1:
                raise ValueError("The compound file does not contain a supported Office document.")
            return formats.pop()
    except OSError:
        raise ValueError("The legacy Office file is unreadable.") from None


def rtf_text(path):
    from striprtf.striprtf import rtf_to_text

    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("RTF processing is limited to 8 MiB.")
    data = path.read_bytes().decode("latin-1").lstrip()
    if not re.match(r"\{\\rtf[1-9](?=\D)", data) or re.search(
        r"\\(?:object|objdata|field|bin)(?![a-z])", data, re.IGNORECASE
    ):
        raise ValueError("Only RTF without fields, embedded objects or binary groups is supported.")
    try:
        return rtf_to_text(data)
    except (UnicodeError, ValueError, LookupError, IndexError):
        raise ValueError("The RTF text is unreadable.") from None


def ebook_format(path, head):
    if len(head) < 86 or head[60:68] != b"BOOKMOBI":
        raise ValueError("The eBook container is unreadable.")
    offset = int.from_bytes(head[78:82], "big")
    count = int.from_bytes(head[76:78], "big")
    if count < 1 or not 78 + count * 8 <= offset <= path.stat().st_size - 40:
        raise ValueError("The eBook record directory is invalid.")
    with path.open("rb") as stream:
        stream.seek(offset)
        record = stream.read(40)
    if record[16:20] != b"MOBI" or int.from_bytes(record[12:14], "big"):
        raise ValueError("Only readable, DRM-free MOBI and AZW3 books are supported.")
    return "azw3" if int.from_bytes(record[36:40], "big") >= 8 else "mobi"


def ebook(sources, formats, output, settings, target):
    source = sources[0]
    with source.open("rb") as stream:
        ebook_format(source, stream.read(86))
    run_binary("ebook-convert", (source, target), "Calibre could not read this DRM-free book.",
               timeout=90)


def tools():
    from .engine_images import QUALITY

    heif = (Tool("convert-heif", "Convert HEIC or HEIF", "Convert the primary HEIF image to a raster file.",
                 "Image", ("heic", "heif"), ("png", "jpg", "webp"), convert_heif, (QUALITY,),
                 limitations="Exports the primary image and removes original metadata."),) if installed("pillow_heif") else ()
    books = (
        Tool("convert-kindle-ebook", "Convert Kindle eBook", "Export a DRM-free MOBI or AZW3 book.",
             "eBook", ("mobi", "azw3"), ("epub", "txt"), ebook,
             limitations="DRM-protected books are rejected. TXT output discards formatting."),
    ) if shutil.which("ebook-convert") else ()
    return (*heif, *books)


def heif_format(head):
    if head[4:8] != b"ftyp":
        return None
    brand = head[8:12]
    if brand in {b"heic", b"heix", b"hevc", b"hevx"}:
        return "heic"
    if brand in {b"mif1", b"msf1", b"heif"}:
        return "heif"
    return None


def heif_image(path):
    if not installed("pillow_heif"):
        raise ValueError("HEIF processing is unavailable.")
    from PIL import Image
    from pillow_heif import open_heif

    try:
        file = open_heif(path, convert_hdr_to_8bit=True)
        primary = file[file.primary_index]
        if primary.size[0] * primary.size[1] > Image.MAX_IMAGE_PIXELS:
            raise ValueError("The image exceeds the pixel limit.")
        image = primary.to_pillow().convert("RGBA" if "A" in primary.mode else "RGB")
        image.info.clear()
        return image
    except (OSError, RuntimeError, ValueError):
        raise ValueError("The HEIF image is unreadable or exceeds the processing limit.") from None


def convert_heif(sources, formats, output, settings, target):
    from .engine_images import save

    save(heif_image(sources[0]), target, output, settings["quality"])
