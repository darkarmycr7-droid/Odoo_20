import io
import random
import unittest

from PIL import Image

from odoo.addons.website_sale.tests.common import MockRequest
from odoo.tests import TransactionCase, tagged

from ..models import visual_index
from ..tools import clip


def model_ready():
    try:
        clip.get_model(clip.DEFAULT_MODEL, clip.default_folder())
    except clip.ModelError:
        return False
    return True


@tagged("post_install", "-at_install", "afkary_visual_search")
class TestTokenizer(TransactionCase):

    def test_clip_tokens(self):
        if not model_ready():
            raise unittest.SkipTest("CLIP model files are not installed")
        tokenizer = clip.ClipTokenizer(clip.default_folder() + "/" + clip.MODELS[clip.DEFAULT_MODEL][1])
        self.assertEqual(tokenizer.encode("a photo of a cat"), [49406, 320, 1125, 539, 320, 2368, 49407])


@tagged("post_install", "-at_install", "afkary_visual_search")
class TestVisualSearch(TransactionCase):
    """Real model, real catalogue: needs the model files and published products with images."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not model_ready():
            raise unittest.SkipTest("CLIP model files are not installed")
        cls.website = cls.env["website"].search([], limit=1)
        cls.Index = cls.env["afkary.visual.index"]
        products = cls.Index._indexable_templates().filtered("image_128")
        if len(products) < 5:
            raise unittest.SkipTest("Not enough published products with images")
        cls.index_everything()
        cls.engine = cls.env["afkary.visual.engine"].with_context(website_id=cls.website.id)

    def run(self, result=None):
        # Prices, pricelists and visibility are those of a visitor on the website.
        with MockRequest(self.env, website=self.website):
            return super().run(result)

    @classmethod
    def index_everything(cls):
        """What the background job does, without its commits (not allowed in tests)."""
        model = cls.Index._clip()
        cls.Index._sync_sources()
        cls.env["afkary.visual.label"]._ensure(model)
        todo = cls.Index.search([("state", "=", "pending")])
        cls.Index._embed_names(todo, model)
        todo._embed_images(model)
        visual_index._cache.pop(cls.env.cr.dbname, None)

    def photo_of(self, row):
        """A customer's photo of a catalogue product: cropped, turned a little, recompressed."""
        image = Image.open(io.BytesIO(bytes(row.image_512))).convert("RGB")
        width, height = image.size
        image = image.crop((width * 0.05, height * 0.04, width * 0.95, height * 0.97))
        image = image.rotate(3, fillcolor=(240, 240, 240)).resize((800, int(800 * height / width)))
        stream = io.BytesIO()
        image.save(stream, "JPEG", quality=80)
        return stream.getvalue()

    def visible_row(self):
        visible = set(self.engine._visible_template_ids())
        rows = self.Index.search([("state", "=", "indexed"), ("product_id", "=", False)])
        rows = rows.filtered(lambda row: row.product_tmpl_id.id in visible)
        self.assertTrue(rows, "some product should be indexed and visible")
        return rows[0]

    def test_index_covers_published_products(self):
        status = self.Index._status()
        self.assertFalse(status["problem"])
        self.assertGreater(status["indexed"], 0)
        indexed = set(self.Index.search([]).product_tmpl_id.ids)
        self.assertLessEqual(indexed, set(self.Index._indexable_templates().ids), "only published products")

    def test_finds_the_product_photographed(self):
        row = self.visible_row()
        search = self.engine._search(self.photo_of(row), mode="exact")
        self.assertTrue(search.candidates)
        self.assertEqual(search.candidates[0]["template_id"], row.product_tmpl_id.id)
        self.assertTrue(search.candidates[0]["exact"])
        results = self.engine._results(search)
        self.assertEqual(results["cards"][0]["template_id"], row.product_tmpl_id.id)
        self.assertLessEqual(len(results["cards"]), 8, "first page")
        for card in results["cards"]:
            self.assertTrue(card["price"], "every card shows a real price")
            self.assertTrue(0 <= card["score"] <= 100)

    def test_unpublished_product_disappears(self):
        row = self.visible_row()
        template = row.product_tmpl_id
        photo = self.photo_of(row)
        template.is_published = False
        self.Index._sync_sources()
        visual_index._cache.pop(self.env.cr.dbname, None)
        self.assertFalse(self.Index.search([("product_tmpl_id", "=", template.id)]))
        search = self.engine._search(photo)
        self.assertNotIn(template.id, [c["template_id"] for c in search.candidates])

    def test_noise_shows_nothing(self):
        rng = random.Random(7)
        noise = Image.frombytes("RGB", (256, 256), bytes(rng.randrange(256) for _ in range(256 * 256 * 3)))
        stream = io.BytesIO()
        noise.save(stream, "PNG")
        search = self.engine._search(stream.getvalue())
        results = self.engine._results(search)
        self.assertFalse(results["cards"], "never fill the page with unrelated products")
        self.assertIn(results["notice"], ("no_match", "unrelated"))

    def test_filters_and_words_keep_the_search(self):
        row = self.visible_row()
        search = self.engine._search(self.photo_of(row))
        everything = self.engine._results(search)
        cheaper = self.engine._results(search, message="cheaper")
        self.assertLessEqual(cheaper["total"], everything["total"])
        none = self.engine._results(search, filters={"price_max": 0.0001})
        self.assertEqual(none["total"], 0)
        again = self.engine._results(search)
        self.assertEqual(again["total"], everything["total"], "filters never change the stored search")
