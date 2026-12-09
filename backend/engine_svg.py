import re
import shutil
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from .engine_common import read_text, run_binary

SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED_TAGS = frozenset({
    "svg", "g", "defs", "symbol", "use", "path", "rect", "circle", "ellipse", "line",
    "polyline", "polygon", "text", "tspan", "title", "desc", "linearGradient", "radialGradient",
    "stop", "clipPath", "mask", "pattern", "marker",
})


@lru_cache(maxsize=1)
def available():
    if not shutil.which("ffmpeg"):
        return False
    try:
        output = run_binary("ffmpeg", ("-hide_banner", "-decoders"), "FFmpeg could not list its decoders.", timeout=8)
    except ValueError:
        return False
    return b"librsvg" in output


def is_svg(beginning):
    prefix = re.sub(r"^\s*(?:(?:<\?[^?]*\?>|<!--.*?-->)\s*)*", "", beginning, flags=re.S)
    return bool(re.match(r"<(?:[A-Za-z_][\w.-]*:)?svg(?:\s|>)", prefix))


def validated_xml(source):
    content = read_text(source, limit=2 * 1024 * 1024)
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", content, re.IGNORECASE):
        raise ValueError("The SVG must be a standalone image with no linked stylesheets or XML entities.")
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        raise ValueError("The SVG XML is invalid.") from None
    if root.tag not in ("svg", f"{{{SVG_NS}}}svg"):
        raise ValueError("The file does not have a valid SVG root element.")
    stack = [(root, 0)]
    node_count = 0
    while stack:
        element, level = stack.pop()
        node_count += 1
        namespace, _, tag = element.tag.rpartition("}")
        if tag not in ALLOWED_TAGS or namespace not in ("", f"{{{SVG_NS}"):
            raise ValueError("This SVG contains unsupported dynamic, external or advanced vector elements.")
        if node_count > 10000 or level > 48:
            raise ValueError("The SVG exceeds the supported complexity limit.")
        stack.extend((child, level + 1) for child in element)
        for name, value in element.attrib.items():
            key = name.split("}")[-1].lower()
            if key.startswith("on") or key in ("base", "src", "srcset"):
                raise ValueError("This SVG contains scripting or an external resource reference.")
            if key == "href" and not re.fullmatch(r"#[A-Za-z_][\w.-]*", value):
                raise ValueError("SVG resource references must point to elements in the same file.")
            if "\\" in value or "/*" in value:
                raise ValueError("This SVG contains unsupported escaped or commented attributes.")
            without_fragments = re.sub(r"url\(\s*['\"]?#[A-Za-z_][\w.-]*['\"]?\s*\)", "", value, flags=re.I)
            if re.search(r"url\s*\(", without_fragments, flags=re.I):
                raise ValueError("SVG paint references must point to elements in the same file.")
    for attr in ("width", "height"):
        value = root.get(attr)
        if value:
            match = re.fullmatch(r"\s*(\d{1,5}(?:\.\d+)?)\s*(?:px)?\s*", value)
            if not match or not 0 < float(match.group(1)) <= 4000:
                raise ValueError("SVG width and height must be between 1 and 4,000 pixels when supplied.")
    return root


def raster(source):
    if not available():
        raise ValueError("SVG rasterization is unavailable on this worker.")
    root = validated_xml(source)
    with TemporaryDirectory(prefix="svg-", dir=source.parent) as folder:
        local = Path(folder)
        staged = local / "image.svg"
        target = local / "image.png"
        staged.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
        run_binary("ffmpeg", (
            "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file", "-max_alloc", "67108864",
            "-threads", "1", "-c:v", "librsvg", "-f", "svg_pipe", "-i", staged,
            "-vf", "scale=w='min(iw,1600)':h='min(ih,1600)':force_original_aspect_ratio=decrease",
            "-frames:v", "1", "-c:v", "png", "-threads", "1", "-f", "image2", "-update", "1", target,
        ), "The SVG could not be rendered.", cwd=local, timeout=15)
        with Image.open(target, formats=["PNG"]) as image:
            return image.convert("RGBA")
