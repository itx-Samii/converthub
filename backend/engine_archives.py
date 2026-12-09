import bz2
import gzip
import json
import lzma
import re
import stat
import tarfile
import zipfile
from contextlib import ExitStack, contextmanager
from pathlib import PurePosixPath
from tempfile import SpooledTemporaryFile

from .engine_common import Tool, choice, control

ARCHIVES = ("zip", "tar", "gz", "bz2", "xz")
try:
    import libarchive
    from libarchive.exception import ArchiveError
except (ImportError, OSError):
    EXTRA = ()
else:
    EXTRA = ("rar", "7z")
ARCHIVE_INPUTS = (*ARCHIVES, *EXTRA)
COMPRESSED = {"gz": gzip.GzipFile, "bz2": bz2.BZ2File, "xz": lzma.LZMAFile}
WRITE_MODES = {"tar": "w:", "gz": "w:gz", "bz2": "w:bz2", "xz": "w:xz"}
MAX_EXPANDED = 128 * 1024 * 1024
MAX_ENTRIES = 1500
PASSWORD = control("password", "Archive password", "password", default="")


def safe_name(name):
    if not isinstance(name, str) or "\\" in name or re.search(r"[:\x00-\x1f\x7f]", name):
        raise ValueError("An archive member has an unsafe path.")
    parts = PurePosixPath(name).parts
    if not parts or name.startswith("/") or ".." in parts or len(name) > 512:
        raise ValueError("An archive member has an unsafe path.")
    return str(PurePosixPath(name))


def bounded_copy(source, destination, max_bytes):
    written = 0
    while chunk := source.read(min(1024 * 1024, max_bytes - written + 1)):
        written += len(chunk)
        if written > max_bytes:
            raise ValueError("The expanded archive exceeds its safety limit.")
        destination.write(chunk)
    return written


def extra_signature(head):
    if head.startswith((b"Rar!\x1a\x07\x00", b"Rar!\x1a\x07\x01\x00")):
        return "rar"
    if head.startswith(b"7z\xbc\xaf\x27\x1c"):
        return "7z"
    return None


@contextmanager
def extra_entries(path, format, password):
    if format not in EXTRA:
        raise ValueError("The archive reader is unavailable.")
    with path.open("rb") as source:
        signature = source.read(8)
    if extra_signature(signature) != format:
        raise ValueError("The archive signature does not match the detected format.")
    reader_format = "rar5" if signature.endswith(b"\x01\x00") else format
    try:
        with ExitStack() as resources:
            reader = resources.enter_context(libarchive.file_reader(
                str(path), format_name="7zip" if format == "7z" else reader_format,
                filter_name="none", passphrase=password or None,
            ))
            names = set()
            files = []
            expanded = 0
            limit = min(MAX_EXPANDED, max(path.stat().st_size * 300, 4 * 1024 * 1024))
            for index, member in enumerate(reader):
                if index >= MAX_ENTRIES:
                    raise ValueError("The archive exceeds the member limit.")
                name = safe_name(member.pathname)
                if member.isdir:
                    continue
                if not member.isreg or member.linkpath or name.casefold() in names or member.size is None:
                    raise ValueError("Archive links, special files and duplicate paths are unsupported.")
                declared = member.size
                if declared < 0 or expanded + declared > limit:
                    raise ValueError("The expanded archive exceeds its safety limit.")
                names.add(name.casefold())
                staged = resources.enter_context(SpooledTemporaryFile(max_size=2 * 1024 * 1024))
                length = 0
                for block in member.get_blocks():
                    length += len(block)
                    if length > declared:
                        raise ValueError("An archive member has an invalid size.")
                    staged.write(block)
                if length != declared:
                    raise ValueError("An archive member has an invalid size.")
                expanded += length
                files.append((name, length, staged))
            yield files, _BorrowedFile
    except ArchiveError:
        raise ValueError("The archive is unreadable or uses unsupported encryption.") from None


@contextmanager
def archive_entries(path, format, password=""):
    if format in ("rar", "7z"):
        with extra_entries(path, format, password) as result:
            yield result
        return
    try:
        if format == "zip":
            with zipfile.ZipFile(path) as archive:
                members = archive.infolist()
                if len(members) > MAX_ENTRIES:
                    raise ValueError("The archive exceeds the member limit.")
                names = set()
                files = []
                size = 0
                for member in members:
                    name = safe_name(member.filename)
                    if member.is_dir():
                        continue
                    unix_type = stat.S_IFMT(member.external_attr >> 16) if member.create_system == 3 else 0
                    if unix_type not in (0, stat.S_IFREG) or name.casefold() in names:
                        raise ValueError("Archive links, special files and duplicate paths are unsupported.")
                    names.add(name.casefold())
                    size += member.file_size
                    if size > MAX_EXPANDED or member.file_size > max(member.compress_size * 300, 4 * 1024 * 1024):
                        raise ValueError("The expanded archive exceeds its safety limit.")
                    files.append((name, member.file_size, member))
                yield files, lambda member: archive.open(member, pwd=password.encode() or None)
            return

        with SpooledTemporaryFile(max_size=4 * 1024 * 1024) as decoded:
            if format in COMPRESSED:
                with COMPRESSED[format](path) as compressed:
                    bounded_copy(compressed, decoded, min(MAX_EXPANDED, max(path.stat().st_size * 300, 4 * 1024 * 1024)))
                decoded.seek(0)
                try:
                    archive = tarfile.open(fileobj=decoded, mode="r:", errorlevel=2)
                except tarfile.ReadError:
                    decoded.seek(0, 2)
                    size = decoded.tell()
                    yield [("contents", size, None)], lambda _: _BorrowedFile(decoded)
                    return
            else:
                archive = tarfile.open(path, mode="r:", errorlevel=2)
            with archive:
                members = []
                names = set()
                size = 0
                for idx, member in enumerate(archive):
                    if idx >= MAX_ENTRIES:
                        raise ValueError("The archive exceeds the member limit.")
                    name = safe_name(member.name)
                    if member.isdir():
                        continue
                    if not member.isfile() or member.issparse() or name.casefold() in names:
                        raise ValueError("Archive links, special files and duplicate paths are unsupported.")
                    names.add(name.casefold())
                    size += member.size
                    if size > MAX_EXPANDED:
                        raise ValueError("The expanded archive exceeds its safety limit.")
                    members.append((name, member.size, member))
                yield members, archive.extractfile
    except (OSError, EOFError, lzma.LZMAError, zipfile.BadZipFile, tarfile.TarError):
        raise ValueError("The archive is unreadable or corrupt.") from None
    except (RuntimeError, NotImplementedError):
        raise ValueError("Check the archive password and its compression or encryption support.") from None


class _BorrowedFile:
    def __init__(self, handle):
        self.handle = handle

    def __enter__(self):
        self.handle.seek(0)
        return self.handle

    def __exit__(self, *_):
        return None


def write_entries(entries, open_entry, target, output, level=6):
    if output == "zip":
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=level) as archive:
            for name, size, member in entries:
                with open_entry(member) as source, archive.open(name, "w") as destination:
                    if bounded_copy(source, destination, size) != size:
                        raise ValueError("An archive member has an invalid size.")
        return

    with tarfile.open(target, WRITE_MODES[output]) as archive:
        for name, size, member in entries:
            with open_entry(member) as source:
                info = tarfile.TarInfo(name)
                info.size = size
                archive.addfile(info, source)


def transform(sources, formats, output, options, target):
    with archive_entries(sources[0], formats[0], options.get("password", "")) as (entries, open_entry):
        if output == "json":
            listing = [{"name": name, "size": size} for name, size, _ in entries]
            target.write_text(json.dumps(listing, indent=2), encoding="utf-8")
        else:
            write_entries(entries, open_entry, target, output, int(options.get("level", "6")))


def create(sources, formats, output, options, target):
    entries = [(f"file-{index}.{format}", path.stat().st_size, path)
               for index, (path, format) in enumerate(zip(sources, formats), 1)]
    if sum(size for _, size, _ in entries) > MAX_EXPANDED:
        raise ValueError("The archive exceeds the total size limit.")
    write_entries(entries, lambda path: path.open("rb"), target, output, int(options["level"]))


def tools(all_formats):
    return (
        Tool("create-archive", "Create archive", "Package several files in a single archive.", "Archive",
             all_formats, ARCHIVES, create, (choice("level", "ZIP compression level", ("1", "6", "9"), "6"),),
             multiple=True, instructions="Add files in the order you want them packed.",
             limitations="Entries use numbered names. GZ, BZ2 and XZ wrap a TAR archive."),
        Tool("extract-archive", "Extract archive", "Read archive contents and download the recovered files in a ZIP.", "Archive",
             ARCHIVE_INPUTS, ("zip",), transform, (PASSWORD,), limitations="Accepts standard ZipCrypto passwords. Archive links, duplicate paths and special files are rejected."),
        Tool("archive-contents", "List archive contents", "Export file names and sizes from an archive as JSON.", "Archive",
             ARCHIVE_INPUTS, ("json",), transform),
        Tool("convert-archive", "Convert archive", "Repack an archive into another compression format.", "Archive",
             ARCHIVE_INPUTS, ARCHIVES, transform, (PASSWORD,),
             limitations="GZ, BZ2 and XZ wrap a TAR archive. A single compressed stream uses the entry name contents."),
    )
