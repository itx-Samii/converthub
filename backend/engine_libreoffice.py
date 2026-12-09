import os
import posixpath
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import engine_extra, engine_pdf
from .engine_archives import archive_entries
from .engine_common import Tool, choice, run_binary

FILTERS = {
    "docx": ("Office Open XML Text", "writer_pdf_Export"),
    "odt": ("writer8", "writer_pdf_Export"),
    "xlsx": ("Calc MS Excel 2007 XML", "calc_pdf_Export"),
    "ods": ("calc8", "calc_pdf_Export"),
    "pptx": ("Impress MS PowerPoint 2007 XML", "impress_pdf_Export"),
    "odp": ("impress8", "impress_pdf_Export"),
}
LEGACY = {
    "doc": ("MS Word 97", "writer_pdf_Export"),
    "xls": ("MS Excel 97", "calc_pdf_Export"),
    "ppt": ("MS PowerPoint 97", "impress_pdf_Export"),
}
LIMITATIONS = (
    "Preserves layout where supported by LibreOffice. Font substitutions and layout changes can occur. "
    "Documents with macros, linked external resources, embedded objects or dynamic features are rejected."
)

PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">
  <prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop>
  <prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop>
</item>
<item oor:path="/org.openoffice.Office.Writer/Update">
  <prop oor:name="Link" oor:op="fuse"><value>0</value></prop>
</item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update">
  <prop oor:name="Link" oor:op="fuse"><value>2</value></prop>
</item>
<item oor:path="/org.openoffice.Office.Common/Misc">
  <prop oor:name="UseOpenCL" oor:op="fuse"><value>false</value></prop>
</item>
</oor:items>
"""


def available():
    return (os.environ.get("CONVERTHUB_LIBREOFFICE", "").lower() in ("1", "yes", "true")
            and bool(shutil.which("soffice") or shutil.which("libreoffice")))


def _preflight(source):
    with archive_entries(source, "zip") as (entries, opener):
        names = {name for name, _, _ in entries}
        for name, size, member in entries:
            lowered = name.lower()
            printer_settings = re.fullmatch(r"ppt/printersettings/printersettings[0-9]+\.bin", lowered)
            if ("vbaproject" in lowered or lowered.startswith(("scripts/", "basic/", "customui/"))
                    or "/embeddings/" in lowered or "/externallinks/" in lowered
                    or lowered.endswith(".bin") and not printer_settings
                    or lowered.endswith((".vba", ".exe", ".jar", ".dll", ".class", ".oxt"))):
                raise ValueError("Layout conversion does not accept documents with scripts, external links or embedded objects.")
            if not lowered.endswith((".xml", ".rels", ".vml")):
                continue
            if size > 12 * 1024 * 1024:
                raise ValueError("A document component exceeds its size limit.")
            with opener(member) as handle:
                decoded = handle.read(size + 1)
            marker = decoded.replace(b"\x00", b"").upper()
            if any(token in marker for token in (b"<!DOCTYPE", b"<!ENTITY", b"MACROENABLED")):
                raise ValueError("Layout conversion does not accept macro-enabled documents or custom XML entities.")
            try:
                root = ET.fromstring(decoded)
            except ET.ParseError:
                raise ValueError("A document component is not valid XML.") from None
            for element in root.iter():
                tag = element.tag.split("}")[-1].lower()
                if (tag.startswith(("dde", "script", "event-listener")) or tag in
                        ("oleobject", "object-ole", "embeddedobject", "externalreference", "externallink")):
                    raise ValueError("Layout conversion does not accept active or linked content.")
                if element.get("TargetMode", "").lower() not in ("", "internal"):
                    raise ValueError("Layout conversion does not accept externally linked resources.")
                for raw_key, value in element.attrib.items():
                    key = raw_key.split("}")[-1].lower()
                    if key in ("href", "src", "target", "data", "action"):
                        _relative_only(value, name, names, relationship=key == "target" and lowered.endswith(".rels"))
                    if key == "formula":
                        _validate_formula(value)
                if tag == "f":
                    _validate_formula(element.text or "")


def _relative_only(value, member, names, *, relationship):
    if re.search(r"[:%\\\x00-\x20]", value) or value.startswith("//"):
        raise ValueError("Layout conversion does not accept external resource references.")
    if relationship:
        prefix = posixpath.dirname(posixpath.dirname(member))
        normalized = posixpath.normpath(posixpath.join(prefix, value)) if not value.startswith("/") else value[1:]
        if normalized not in names:
            raise ValueError("A document relationship points outside the package or to a missing member.")
    elif value.startswith("/") or ".." in value.split("/"):
        raise ValueError("Layout conversion does not accept external resource references.")


def _validate_formula(value):
    if re.search(r"(?i)\b(?:WEBSERVICE|HYPERLINK|DDE|RTD|FILTERXML|IMPORTDATA)\s*\(|\[[^\]]+\.xl", value):
        raise ValueError("Layout conversion does not accept formulas that reference external resources.")


def render(sources, formats, output, settings, target):
    if not available() or formats[0] not in (FILTERS | LEGACY):
        raise ValueError("LibreOffice layout conversion is unavailable on this worker.")
    if formats[0] in LEGACY:
        if engine_extra.office_format(sources[0]) != formats[0]:
            raise ValueError("The legacy Office document does not match its detected format.")
    else:
        _preflight(sources[0])
    executable = "soffice" if shutil.which("soffice") else "libreoffice"
    distro_binary = Path("/usr/lib/libreoffice/program/soffice.bin")
    if distro_binary.is_file():
        executable = str(distro_binary)
    input_filter, export_filter = (FILTERS | LEGACY)[formats[0]]
    with TemporaryDirectory(prefix="office-", dir=target.parent) as folder:
        local = Path(folder)
        profile = local / "profile"
        user = profile / "user"
        user.mkdir(parents=True)
        (user / "registrymodifications.xcu").write_text(PROFILE, encoding="utf-8")
        staged = local / f"source.{formats[0]}"
        shutil.copyfile(sources[0], staged)
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        env.update(TMPDIR=folder, XDG_CACHE_HOME=folder, XDG_CONFIG_HOME=folder,
                   OSL_SOCKET_PATH=str(target.parent.resolve()), SAL_USE_VCLPLUGIN="svp", OMP_THREAD_LIMIT="2")
        run_binary(executable, (
            f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
            "--nodefault", "--nolockcheck", f"--infilter={input_filter}",
            "--convert-to", f"pdf:{export_filter}", "--outdir", local, staged,
        ), "LibreOffice could not render this document.", timeout=45, cwd=local, env=env, restart_code=81)
        generated = local / "source.pdf"
        if not generated.is_file():
            raise ValueError("LibreOffice could not render this document with the supported filter.")
        engine_pdf.combine([generated], ["pdf"], "pdf", {}, target)


def presentation_images(sources, formats, output, settings, target):
    # Keep LibreOffice's IPC directory at the worker staging root. Another path
    # component here can exceed the Unix socket path limit in the container.
    with NamedTemporaryFile(dir=target.parent, suffix=".pdf") as intermediate:
        temporary = Path(intermediate.name)
        render(sources, formats, "pdf", {}, temporary)
        engine_pdf.export_images([temporary], ["pdf"], output, settings, target)


def tools():
    if not available():
        return ()
    legacy = (Tool("legacy-office-to-pdf", "Legacy Office to PDF",
                   "Render a DOC, XLS or PPT document as PDF.", "Document",
                   tuple(LEGACY), ("pdf",), render, limitations=LIMITATIONS),) if engine_extra.installed("olefile") else ()
    return (
        *legacy,
        Tool("office-layout-to-pdf", "Office document to PDF", "Render a Word, spreadsheet or presentation layout to PDF.",
             "Document", tuple(FILTERS), ("pdf",), render, limitations=LIMITATIONS),
        Tool("presentation-to-images", "Slides to images", "Export each rendered slide as a JPG or PNG inside a ZIP.",
             "Presentation", ("pptx", "odp"), ("zip",), presentation_images,
             (choice("format", "Slide image format", ("png", "jpg"), "png"),), limitations=LIMITATIONS),
    )
