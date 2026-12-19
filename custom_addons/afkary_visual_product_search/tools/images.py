"""Checks on the pictures customers send. Nothing here writes to disk.

The format is read from the content, never from the file name or the type the
browser announced. Pictures are opened by Pillow with a pixel cap that stops
"decompression bombs" (a small file that unpacks to a huge picture).
"""

import io
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError

# Odoo only loads Pillow's basic formats (odoo/tools/image.py): load WebP too.
try:
    from PIL import WebPImagePlugin  # noqa: F401
except ImportError:  # Pillow built without WebP: such photos are refused as "format"
    pass

FORMATS = {"JPEG", "PNG", "WEBP", "MPO"}  # MPO: JPEG with a depth map, as some phones save
MIN_SIDE = 64
MAX_SIDE = 8000
MAX_PIXELS = 40_000_000
WORK_SIZE = 640  # the model looks at 224 px: keep a little more for the colours


class ImageRejected(Exception):
    """The picture cannot be used. ``code`` says why, for the customer's message."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _signature_ok(data):
    return (
        data[:3] == b"\xff\xd8\xff"  # JPEG
        or data[:8] == b"\x89PNG\r\n\x1a\n"
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def flatten(image):
    """RGB on a white background: transparent areas would otherwise turn black."""
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, image).convert("RGB")
    return image.convert("RGB")


def load_upload(data, max_bytes):
    """Return a small RGB copy of an uploaded picture.

    :raise ImageRejected: code ``size``, ``empty``, ``format``, ``small``, ``large`` or ``corrupt``
    """
    if not data:
        raise ImageRejected("empty")
    if len(data) > max_bytes:
        raise ImageRejected("size")
    if not _signature_ok(data):
        raise ImageRejected("format")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            if image.format not in FORMATS:
                raise ImageRejected("format")
            width, height = image.size
            if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE:
                raise ImageRejected("large")
            if min(width, height) < MIN_SIDE:
                raise ImageRejected("small")
            image.verify()  # structure of the file, before decoding any pixel
            image = Image.open(io.BytesIO(data))
            image.seek(0)  # first frame of an animated picture
            image.draft("RGB", (WORK_SIZE * 2, WORK_SIZE * 2))  # JPEG: decode at a lower resolution
            image = flatten(ImageOps.exif_transpose(image))
    except ImageRejected:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ImageRejected("large") from None
    except UnidentifiedImageError:
        raise ImageRejected("format") from None
    except (OSError, SyntaxError, ValueError, EOFError):
        raise ImageRejected("corrupt") from None
    image.thumbnail((WORK_SIZE, WORK_SIZE), Image.Resampling.LANCZOS)
    return image


def quality_issues(image):
    """Hints about a poor picture: ``dark``, ``bright`` or ``blurry`` (search still runs)."""
    from PIL import ImageFilter, ImageStat
    gray = image.convert("L")
    mean = ImageStat.Stat(gray).mean[0]
    issues = []
    if mean < 35:
        issues.append("dark")
    elif mean > 245:
        issues.append("bright")
    # Edge strength without the picture's own border, which the filter marks as an edge.
    # Measured on 37 photos at 640 px: sharp ones 123 to 4300, the same blurred 4 to 77.
    edges = gray.filter(ImageFilter.FIND_EDGES)
    width, height = edges.size
    if width > 8 and height > 8 and ImageStat.Stat(edges.crop((2, 2, width - 2, height - 2))).var[0] < 90:
        issues.append("blurry")
    return issues


def catalogue_image(data):
    """Open a product image stored in Odoo (trusted, but maybe broken)."""
    image = Image.open(io.BytesIO(data))
    image.seek(0)
    image.draft("RGB", (WORK_SIZE, WORK_SIZE))
    image = flatten(ImageOps.exif_transpose(image))
    image.thumbnail((WORK_SIZE, WORK_SIZE), Image.Resampling.LANCZOS)
    return image


# ---------------------------------------------------------------------------
# Colour of the object, measured on the pixels
# ---------------------------------------------------------------------------

def _to_lab(rgb):
    """sRGB (0-255, shape (n, 3)) to CIE Lab, where distances follow what the eye sees."""
    import numpy as np
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    xyz /= np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], axis=1)


def dominant_colors(image, palette):
    """Main colours of the object in a picture, as keys of ``palette`` ({key: ("#rrggbb", ...)}).

    The background is the colour of the picture's border when that border is
    plain (product photos); otherwise the centre of the picture is used.
    """
    import numpy as np
    small = np.asarray(image.convert("RGB").resize((96, 96)), dtype=np.float64)
    border = np.concatenate([small[:4].reshape(-1, 3), small[-4:].reshape(-1, 3),
                             small[:, :4].reshape(-1, 3), small[:, -4:].reshape(-1, 3)])
    pixels = small.reshape(-1, 3)
    background = np.median(border, axis=0)
    distance = np.linalg.norm(pixels - background, axis=1)
    if np.abs(border - background).mean() < 12:  # plain background: keep what differs from it
        foreground = pixels[distance > 40]
    else:
        # A scene: the object is what stands out most from the surroundings, mostly near the centre.
        y, x = np.mgrid[0:96, 0:96]
        centred = 1.0 - (np.hypot(x - 47.5, y - 47.5) / 68).reshape(-1)
        weight = distance * (0.4 + centred)
        foreground = pixels[weight >= np.quantile(weight, 0.65)]
    if len(foreground) < len(pixels) * 0.03:
        foreground = pixels
    keys = list(palette)
    shades = [(index, shade) for index, key in enumerate(keys) for shade in palette[key]]
    references = _to_lab(np.array([[int(shade[i:i + 2], 16) for i in (1, 3, 5)] for _index, shade in shades], dtype=np.float64))
    owners = np.array([index for index, _shade in shades])
    lab = _to_lab(foreground)
    nearest = owners[np.argmin(((lab[:, None, :] - references[None, :, :]) ** 2).sum(axis=2), axis=1)]
    counts = np.bincount(nearest, minlength=len(keys)) / len(nearest)
    order = np.argsort(-counts)
    if counts[order[0]] < 0.35:  # many colours: none can be called the main one
        return []
    first = keys[order[0]]
    result = [first]
    if counts[order[1]] >= 0.25 and counts[order[1]] >= counts[order[0]] * 0.6:
        result.append(keys[order[1]])
    return result
