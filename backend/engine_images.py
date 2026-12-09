import re
import warnings

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

from . import engine_svg
from .engine_common import Tool, choice, number, text

Image.MAX_IMAGE_PIXELS = 25_000_000
Image.init()

PIL_FORMATS = {
    "jpg": "JPEG", "png": "PNG", "webp": "WEBP", "gif": "GIF", "tiff": "TIFF",
    "bmp": "BMP", "ico": "ICO", "avif": "AVIF",
}
RASTER_INPUTS = tuple(key for key, value in PIL_FORMATS.items() if value in Image.OPEN)
IMAGE_INPUTS = (*RASTER_INPUTS, *(("svg",) if engine_svg.available() else ()))
IMAGE_OUTPUTS = tuple(key for key, value in PIL_FORMATS.items() if value in Image.SAVE)
PIL_ALIASES = {value: key for key, value in PIL_FORMATS.items()}
QUALITY = number("quality", "Quality", 85, 1, 100)
STILL_IMAGES = "The first frame is used for animated and multi-page images. Original metadata is removed."


def decode(path, verify=False):
    with path.open("rb") as handle:
        start = handle.read(8192).decode("utf-8-sig", "ignore")
    if start.lstrip().startswith("<") and engine_svg.is_svg(start):
        if verify:
            engine_svg.validated_xml(path)
            return "svg"
        return engine_svg.raster(path)
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(path, formats=[PIL_FORMATS[x] for x in RASTER_INPUTS]) as image:
                if verify:
                    image.verify()
                    return PIL_ALIASES[image.format]
                image = ImageOps.exif_transpose(image)
                normalized = image.convert("RGBA" if image.has_transparency_data else "RGB")
                normalized.info.clear()
                return normalized
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError,
                Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise ValueError("The image is corrupt, unsupported, or exceeds the pixel limit.") from None


def as_rgb(image):
    if image.mode == "RGB":
        return image
    background = Image.new("RGB", image.size, "white")
    background.paste(image, mask=image.getchannel("A"))
    return background


def save(image, target, output, quality):
    kwargs = {}
    if output in ("jpg", "webp", "avif"):
        kwargs["quality"] = quality
    if output == "jpg":
        image = as_rgb(image)
        kwargs["optimize"] = True
    elif output == "png":
        kwargs["compress_level"] = 9
    elif output == "tiff":
        kwargs["compression"] = "tiff_adobe_deflate"
    elif output == "ico":
        image = ImageOps.pad(image, (min(image.width, 256), min(image.width, 256)), color="#ffffff00"
                             if image.mode == "RGBA" else "white")
        kwargs["sizes"] = [image.size]
    elif output == "bmp":
        image = as_rgb(image)
    image.save(target, format=PIL_FORMATS[output], **kwargs)


def transform(action):
    def execute(sources, formats, output, options, target):
        image = decode(sources[0])
        if action == "resize":
            image.thumbnail((options["width"], options["height"]), Image.Resampling.LANCZOS)
        elif action == "rotate":
            image = image.rotate(-int(options["degrees"]), expand=True)
        elif action == "crop":
            left, top = options["left"], options["top"]
            right, bottom = left + options["width"], top + options["height"]
            if right > image.width or bottom > image.height:
                raise ValueError("The crop must fit within the image.")
            image = image.crop((left, top, right, bottom))
        save(image, target, output, options.get("quality", 85))
    return execute


def remove_background(sources, formats, output, options, target):
    color = options["color"]
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        raise ValueError("Enter a six-digit hex color such as #ffffff.")
    image = decode(sources[0]).convert("RGBA")
    difference = ImageChops.difference(image.convert("RGB"), Image.new("RGB", image.size, color))
    red, green, blue = difference.split()
    distance = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    opaque = distance.point([0 if value <= options["tolerance"] else 255 for value in range(256)])
    image.putalpha(ImageChops.multiply(image.getchannel("A"), opaque))
    save(image, target, output, 85)


def images_to_pdf(sources, formats, output, options, target):
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    canvas = Canvas(str(target))
    for source in sources:
        image = as_rgb(decode(source))
        width, height = image.size
        scale = min(1, 1440 / max(width, height))
        width, height = width * scale, height * scale
        canvas.setPageSize((width, height))
        canvas.drawImage(ImageReader(image), 0, 0, width, height)
        canvas.showPage()
    canvas.save()


DIMENSIONS = (number("width", "Width in pixels", 800, 1, 10000),
              number("height", "Height in pixels", 600, 1, 10000))


def tools():
    return (
        Tool("convert-image", "Convert image", "Switch between common image formats.", "Image",
             IMAGE_INPUTS, IMAGE_OUTPUTS, transform("convert"), (QUALITY,), limitations=STILL_IMAGES),
        Tool("compress-image", "Compress image", "Encode an image with adjustable compression quality.", "Image",
             IMAGE_INPUTS, tuple(x for x in ("jpg", "webp", "avif") if x in IMAGE_OUTPUTS), transform("convert"),
             (QUALITY,), limitations=f"{STILL_IMAGES} Output size varies with the source and target format."),
        Tool("resize-image", "Resize image", "Fit an image within the selected dimensions while preserving its proportions.", "Image",
             IMAGE_INPUTS, IMAGE_OUTPUTS, transform("resize"), (*DIMENSIONS, QUALITY),
             limitations=f"{STILL_IMAGES} Images smaller than the selected dimensions keep their original size."),
        Tool("crop-image", "Crop image", "Keep the selected rectangle from an image.", "Image",
             IMAGE_INPUTS, IMAGE_OUTPUTS, transform("crop"),
             (number("left", "Left in pixels", 0, 0, 9999), number("top", "Top in pixels", 0, 0, 9999), *DIMENSIONS, QUALITY),
             limitations=STILL_IMAGES),
        Tool("rotate-image", "Rotate image", "Turn an image clockwise in 90-degree steps.", "Image",
             IMAGE_INPUTS, IMAGE_OUTPUTS, transform("rotate"),
             (choice("degrees", "Clockwise rotation", ("90", "180", "270"), "90"), QUALITY), limitations=STILL_IMAGES),
        Tool("remove-image-metadata", "Remove image metadata", "Remove embedded metadata including camera and location details.", "Image",
             IMAGE_INPUTS, IMAGE_OUTPUTS, transform("convert"), (QUALITY,), limitations=STILL_IMAGES),
        Tool("remove-image-background", "Remove solid background", "Make pixels close to a selected color transparent.", "Image",
             IMAGE_INPUTS, ("png",), remove_background,
             (text("color", "Background color (hex)", "#ffffff", required=True),
              number("tolerance", "Color tolerance", 15, 0, 255)),
             limitations="Best for solid backgrounds. Matching colors inside the subject also become transparent."),
        Tool("images-to-pdf", "Images to PDF", "Combine images into a PDF with one image per page.", "PDF",
             IMAGE_INPUTS, ("pdf",), images_to_pdf, multiple=True, limitations=STILL_IMAGES),
    )
