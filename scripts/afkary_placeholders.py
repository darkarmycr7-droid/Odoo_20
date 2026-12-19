"""Placeholder images for the Afkary website (scratch/review use only).

Flat studio-style illustrations in the brand palette, so the layout can be
reviewed before the real photography exists. Every image carries the word
"placeholder" in its file name; replace them with real photos before launch
(sizes in docs/afkary-website-redesign.md, section 14).

Used by afkary_website_phase4.py; can also run alone to preview:
    python3 scripts/afkary_placeholders.py /tmp/preview
"""
import io
import math

from PIL import Image, ImageDraw, ImageFilter, ImageFont

IVORY, BEIGE, TAUPE, CHARCOAL, OLIVE = "#FAF8F5", "#E7DED2", "#B5A18B", "#262626", "#7C826B"
DEEP_OLIVE, STUDIO, STONE, CLAY, SAND = "#5B6150", "#EFEAE3", "#8C8279", "#B07A5B", "#D8C7AE"
CAPTION_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/ubuntu/Ubuntu[wdth,wght].ttf",
]


def _font(size):
    for path in CAPTION_FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _canvas(w, h, bg, scale=2):
    img = Image.new("RGB", (w * scale, h * scale), bg)
    return img, ImageDraw.Draw(img), scale


def _shadow(img, box, scale):
    """Soft contact shadow under an object."""
    layer = Image.new("L", img.size, 0)
    ImageDraw.Draw(layer).ellipse(box, fill=70)
    layer = layer.filter(ImageFilter.GaussianBlur(14 * scale))
    img.paste(Image.new("RGB", img.size, "#000000"), mask=layer.point(lambda v: v * 0.35))


def _finish(img, w, h):
    out = io.BytesIO()
    img.resize((w, h), Image.LANCZOS).save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return out.getvalue()


# --- product objects (drawn on a 1000×1000 grid, then scaled) ----------------
def _vase(d, s, c):
    d.ellipse([340 * s, 380 * s, 660 * s, 760 * s], fill=c)
    d.rounded_rectangle([440 * s, 250 * s, 560 * s, 450 * s], 20 * s, fill=c)
    d.ellipse([420 * s, 230 * s, 580 * s, 280 * s], fill=c)
    for x in range(380, 640, 40):  # ribs
        d.line([x * s, 420 * s, x * s, 730 * s], fill=_shade(c, -12), width=4 * s)


def _bottle(d, s, c):
    d.rounded_rectangle([400 * s, 330 * s, 600 * s, 760 * s], 70 * s, fill=c)
    d.rounded_rectangle([465 * s, 170 * s, 535 * s, 360 * s], 18 * s, fill=c)
    d.rounded_rectangle([420 * s, 380 * s, 450 * s, 700 * s], 15 * s, fill=_shade(c, 18))


def _pampas(d, s, c):
    d.rounded_rectangle([430 * s, 560 * s, 570 * s, 770 * s], 30 * s, fill=TAUPE)
    for i, ang in enumerate(range(-40, 45, 10)):
        a = math.radians(ang - 90)
        x2, y2 = 500 + 330 * math.cos(a), 580 + 330 * math.sin(a)
        d.line([500 * s, 580 * s, x2 * s, y2 * s], fill=_shade(c, -20), width=5 * s)
        d.ellipse([(x2 - 45) * s, (y2 - 90) * s, (x2 + 45) * s, (y2 + 60) * s], fill=c)


def _candle(d, s, c):
    d.rounded_rectangle([360 * s, 400 * s, 640 * s, 760 * s], 30 * s, fill=c)
    d.ellipse([360 * s, 370 * s, 640 * s, 440 * s], fill=_shade(c, 15))
    d.line([500 * s, 340 * s, 500 * s, 400 * s], fill=CHARCOAL, width=6 * s)
    d.rounded_rectangle([395 * s, 520 * s, 605 * s, 620 * s], 6 * s, fill=IVORY)


def _cushion(d, s, c):
    d.rounded_rectangle([260 * s, 330 * s, 740 * s, 760 * s], 120 * s, fill=c)
    d.line([300 * s, 545 * s, 700 * s, 545 * s], fill=_shade(c, -14), width=3 * s)


def _basket(d, s, c):
    d.polygon([(290 * s, 400 * s), (710 * s, 400 * s), (650 * s, 760 * s), (350 * s, 760 * s)], fill=c)
    for y in range(440, 760, 45):
        d.line([300 * s, y * s, 700 * s, y * s], fill=_shade(c, -16), width=6 * s)
    d.arc([380 * s, 290 * s, 620 * s, 500 * s], 180, 360, fill=_shade(c, -25), width=14 * s)


def _tray(d, s, c):
    d.ellipse([200 * s, 520 * s, 800 * s, 760 * s], fill=_shade(c, -18))
    d.ellipse([200 * s, 500 * s, 800 * s, 740 * s], fill=c)
    d.ellipse([240 * s, 525 * s, 760 * s, 715 * s], fill=_shade(c, 10))


def _plates(d, s, c):
    for i in range(4):
        y = 700 - i * 26
        d.ellipse([230 * s, (y - 110) * s, 770 * s, (y + 60) * s], fill=_shade(c, -8 * (3 - i)))
    d.ellipse([320 * s, 560 * s, 680 * s, 660 * s], fill=_shade(c, 12))


def _jar(d, s, c):
    d.rounded_rectangle([370 * s, 380 * s, 630 * s, 760 * s], 40 * s, fill=c)
    d.rounded_rectangle([355 * s, 320 * s, 645 * s, 400 * s], 16 * s, fill=SAND)
    d.rounded_rectangle([395 * s, 430 * s, 425 * s, 720 * s], 14 * s, fill=_shade(c, 18))


def _dallah(d, s, c):
    d.polygon([(400 * s, 760 * s), (600 * s, 760 * s), (570 * s, 470 * s), (430 * s, 470 * s)], fill=c)
    d.polygon([(445 * s, 470 * s), (555 * s, 470 * s), (530 * s, 330 * s), (470 * s, 330 * s)], fill=_shade(c, -10))
    d.ellipse([470 * s, 280 * s, 530 * s, 340 * s], fill=c)
    d.polygon([(430 * s, 520 * s), (300 * s, 360 * s), (280 * s, 380 * s), (420 * s, 600 * s)], fill=_shade(c, -6))
    d.arc([560 * s, 460 * s, 700 * s, 700 * s], 270, 90, fill=_shade(c, -20), width=16 * s)


def _towel(d, s, c):
    for i, col in enumerate([_shade(c, -10), c, _shade(c, 10)]):
        y = 620 - i * 110
        d.rounded_rectangle([280 * s, y * s, 720 * s, (y + 130) * s], 26 * s, fill=col)
        for x in range(300, 710, 24):
            d.line([x * s, (y + 15) * s, x * s, (y + 115) * s], fill=_shade(col, -6), width=2 * s)


def _organiser(d, s, c):
    d.rounded_rectangle([230 * s, 450 * s, 770 * s, 760 * s], 16 * s, fill=c)
    for box in ([255, 475, 495, 735], [515, 475, 745, 600], [515, 620, 745, 735]):
        d.rounded_rectangle([v * s for v in box], 10 * s, fill=_shade(c, -14))


def _gift(d, s, c):
    d.rounded_rectangle([300 * s, 430 * s, 700 * s, 760 * s], 12 * s, fill=c)
    d.rounded_rectangle([280 * s, 380 * s, 720 * s, 460 * s], 12 * s, fill=_shade(c, 8))
    d.rectangle([475 * s, 380 * s, 525 * s, 760 * s], fill=OLIVE)
    d.ellipse([400 * s, 300 * s, 500 * s, 390 * s], outline=OLIVE, width=16 * s)
    d.ellipse([500 * s, 300 * s, 600 * s, 390 * s], outline=OLIVE, width=16 * s)


def _bag(d, s, c):
    d.polygon([(330 * s, 430 * s), (670 * s, 430 * s), (700 * s, 760 * s), (300 * s, 760 * s)], fill=c)
    d.arc([400 * s, 320 * s, 600 * s, 540 * s], 180, 360, fill=CHARCOAL, width=10 * s)
    for i, col in enumerate([CLAY, OLIVE, SAND]):
        d.ellipse([(380 + i * 90) * s, 560 * s, (450 + i * 90) * s, 630 * s], fill=col)


def _rainbow(d, s, c):
    cols = [CLAY, SAND, OLIVE, TAUPE, DEEP_OLIVE]
    for i, col in enumerate(cols):
        r = 300 - i * 50
        d.pieslice([(500 - r) * s, (760 - r) * s, (500 + r) * s, (760 + r) * s], 180, 360, fill=col)
    d.pieslice([450 * s, 710 * s, 550 * s, 810 * s], 180, 360, fill=STUDIO)


def _lunchbox(d, s, c):
    d.rounded_rectangle([240 * s, 470 * s, 760 * s, 760 * s], 50 * s, fill=c)
    d.rounded_rectangle([230 * s, 430 * s, 770 * s, 510 * s], 30 * s, fill=_shade(c, -14))
    d.line([500 * s, 530 * s, 500 * s, 740 * s], fill=_shade(c, -10), width=8 * s)


SHAPES = {
    "vase": _vase, "bottle": _bottle, "pampas": _pampas, "candle": _candle,
    "cushion": _cushion, "basket": _basket, "tray": _tray, "plates": _plates,
    "jar": _jar, "dallah": _dallah, "towel": _towel, "organiser": _organiser,
    "gift": _gift, "bag": _bag, "rainbow": _rainbow, "lunchbox": _lunchbox,
}


def _shade(hex_color, pct):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    f = (lambda v: v + (255 - v) * pct / 100) if pct > 0 else (lambda v: v * (1 + pct / 100))
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(f(v)))) for v in (r, g, b))


def product_image(shape, color, size=1200, bg=STUDIO):
    """Square studio shot: one object on a warm studio background."""
    img, d, s = _canvas(1000, 1000, bg)
    _shadow(img, [260 * s, 720 * s, 740 * s, 800 * s], s)
    d = ImageDraw.Draw(img)
    SHAPES[shape](d, s, color)
    # Crop around the object so it fills about two thirds of the frame.
    img = img.crop((130 * s, 190 * s, 870 * s, 930 * s))
    return _finish(img, size, size)


def scene_image(w, h, caption, bg=BEIGE, objects=(), accent=TAUPE, dark=False):
    """Lifestyle/banner placeholder: soft shapes, a few objects and a caption."""
    S = 2
    img = Image.new("RGB", (w * S, h * S), bg)
    d = ImageDraw.Draw(img)
    # Back wall arch and floor line, for a calm "room" feel.
    floor = int(h * 0.74)
    d.rectangle([0, floor * S, w * S, h * S], fill=_shade(bg, -6 if not dark else 8))
    aw = int(min(w, h) * 0.55)
    ax = int(w * 0.62) - aw // 2
    d.rounded_rectangle([ax * S, int(h * 0.12) * S, (ax + aw) * S, floor * S], aw * S // 2,
                        fill=_shade(bg, 7 if not dark else -10))
    # Objects standing on the floor, drawn on 1000-unit tiles.
    n = len(objects)
    for i, (shape, color) in enumerate(objects):
        tile = int(h * 0.62)
        cx = int(w * (0.30 + 0.5 * (i + 0.5) / max(n, 1)))
        x0, y0 = cx - tile // 2, floor - int(tile * 0.78)
        layer = Image.new("RGBA", (1000 * S, 1000 * S), (0, 0, 0, 0))
        SHAPES[shape](ImageDraw.Draw(layer), S, color)
        layer = layer.resize((tile * S, tile * S), Image.LANCZOS)
        img.paste(layer, (x0 * S, y0 * S), layer)
    if caption:
        f = _font(max(14, int(h * 0.028)) * S)
        pad = int(h * 0.04) * S
        # Top-left, clear of labels that pages place along the bottom edge.
        d.text((pad, pad), caption, font=f, anchor="lt",
               fill=_shade(bg, -35) if not dark else _shade(bg, 45))
    return _finish(img, w, h)


def wordmark(text="AFKARY", font_file=None, height=160, color=CHARCOAL, tracking=0.14):
    """Transparent PNG wordmark (placeholder logo): letter-spaced serif capitals."""
    size = int(height * 0.62)
    try:
        font = ImageFont.truetype(font_file, size) if font_file else None
    except OSError:
        font = None
    font = font or _font(size)
    gap = int(size * tracking)
    widths = [font.getbbox(ch)[2] - font.getbbox(ch)[0] for ch in text]
    width = sum(widths) + gap * (len(text) - 1) + 8
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = 4
    for ch, w in zip(text, widths):
        d.text((x - font.getbbox(ch)[0], height // 2), ch, font=font, fill=color, anchor="lm")
        x += w + gap
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


if __name__ == "__main__":
    import os
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    os.makedirs(out, exist_ok=True)
    for i, name in enumerate(SHAPES):
        with open(os.path.join(out, f"p_{name}.jpg"), "wb") as fh:
            fh.write(product_image(name, [TAUPE, SAND, OLIVE, IVORY, CLAY, BEIGE][i % 6], 400))
    with open(os.path.join(out, "hero.jpg"), "wb") as fh:
        fh.write(scene_image(1600, 1000, "Placeholder · hero lifestyle photo 1600×1000",
                             objects=[("vase", TAUPE), ("candle", IVORY), ("basket", SAND)]))
    with open(os.path.join(out, "campaign.jpg"), "wb") as fh:
        fh.write(scene_image(1200, 800, "Placeholder · campaign photo 1200×800", bg=DEEP_OLIVE,
                             objects=[("dallah", SAND), ("tray", TAUPE)], dark=True))
