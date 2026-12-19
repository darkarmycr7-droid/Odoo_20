import io

from PIL import Image

from odoo.tests import BaseCase, tagged

from ..tools import images, vocabulary


def encode(image, fmt, **options):
    stream = io.BytesIO()
    image.save(stream, fmt, **options)
    return stream.getvalue()


@tagged("post_install", "-at_install", "afkary_visual_search")
class TestUploadChecks(BaseCase):
    """What a customer may upload: checked on the bytes, never trusting the file name or type."""

    MAX = 8 * 1024 * 1024

    def assertRejected(self, data, code):
        with self.assertRaises(images.ImageRejected) as caught:
            images.load_upload(data, self.MAX)
        self.assertEqual(caught.exception.code, code)

    def test_rejected_files(self):
        self.assertRejected(b"", "empty")
        self.assertRejected(b"not a photo at all" * 40, "format")
        self.assertRejected(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "format")
        self.assertRejected(b"GIF89a" + b"\0" * 200, "format")
        self.assertRejected(encode(Image.new("RGB", (300, 300)), "BMP"), "format")
        self.assertRejected(b"\xff\xd8\xff" + b"\0" * (self.MAX + 1), "size")
        self.assertRejected(encode(Image.new("RGB", (20, 20), "red"), "PNG"), "small")
        # A few kilobytes that would unpack to 400 million pixels.
        self.assertRejected(encode(Image.new("1", (20000, 20000)), "PNG"), "large")

    def test_accepted_files(self):
        photo = Image.new("RGB", (900, 600), (200, 40, 40))
        for fmt in ("JPEG", "PNG", "WEBP"):
            image = images.load_upload(encode(photo, fmt), self.MAX)
            self.assertEqual(image.mode, "RGB")
            self.assertLessEqual(max(image.size), 640, "photos are reduced before analysis")
        transparent = images.load_upload(encode(Image.new("RGBA", (200, 200), (0, 0, 0, 0)), "PNG"), self.MAX)
        self.assertEqual(transparent.getpixel((10, 10)), (255, 255, 255), "transparency becomes white, like product photos")

    def test_main_colour(self):
        product = Image.new("RGB", (400, 400), "white")
        product.paste(Image.new("RGB", (200, 260), (30, 30, 30)), (100, 70))
        self.assertEqual(images.dominant_colors(product, vocabulary.PALETTE)[0], "black")
        product.paste(Image.new("RGB", (200, 260), (190, 40, 35)), (100, 70))
        self.assertEqual(images.dominant_colors(product, vocabulary.PALETTE)[0], "red")
