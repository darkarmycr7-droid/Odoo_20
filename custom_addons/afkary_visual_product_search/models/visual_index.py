"""Image index: one row per published product image, with its embedding.

The rows follow the catalogue through a background job (``_cron_index``):
it lists the images of the products that can be sold on a website, adds the new
ones, marks the changed ones (their checksum differs), removes the others, then
computes the missing embeddings in batches. Product changes trigger the job.

Searches read the rows once per server process into a matrix kept in memory
(``_vectors``). For a catalogue of tens of thousands of images, comparing a
photo with all of them is one matrix product of a few milliseconds, so no
separate vector database is needed. Visibility, prices and stock are never
stored here: they are read from Odoo for each search.
"""

import hashlib
import logging
import threading
import time

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import split_every

from ..tools import clip, images, vocabulary

_logger = logging.getLogger(__name__)

PARAM = "afkary_visual_search."
MAX_ATTEMPTS = 3
SOURCES = {
    # model: (image field holding the original, smaller field read for the embedding)
    "product.product": ("image_variant_1920", "image_variant_512"),
    "product.image": ("image_1920", "image_512"),
    "product.template": ("image_1920", "image_512"),
}
WEIGHTS = {"image": 0.45, "name": 0.35, "category": 0.20}  # what a product is: its photo, name and category

_cache = {}  # database name: (key, vectors)
_cache_lock = threading.Lock()


class AfkaryVisualIndex(models.Model):
    _name = "afkary.visual.index"
    _description = "Visual search: product image index"
    _order = "product_tmpl_id, id"
    _rec_name = "product_tmpl_id"

    product_tmpl_id = fields.Many2one(
        "product.template", string="Product", required=True, readonly=True, index=True, ondelete="cascade")
    product_id = fields.Many2one(
        "product.product", string="Variant", readonly=True, index="btree_not_null", ondelete="cascade",
        help="The variant this image shows, when it is the image of one variant")
    ptav_ids = fields.Char(readonly=True, help="Attribute values the image is attached to (product gallery)")
    source_model = fields.Selection(
        [("product.template", "Main image"), ("product.image", "Gallery image"), ("product.product", "Variant image")],
        string="Image Source", required=True, readonly=True)
    source_id = fields.Integer(required=True, readonly=True)
    checksum = fields.Char(readonly=True)
    signature = fields.Char(readonly=True, help="Name and categories of the product when it was indexed")
    model = fields.Char(readonly=True)
    embedding = fields.Text(readonly=True, prefetch=False)
    name_embedding = fields.Text(readonly=True, prefetch=False)
    color = fields.Char(string="Colour seen", readonly=True)
    state = fields.Selection(
        [("pending", "Waiting"), ("indexed", "Indexed"), ("failed", "Failed")],
        default="pending", required=True, readonly=True, index=True)
    error = fields.Text(readonly=True)
    attempts = fields.Integer(readonly=True)
    indexed_on = fields.Datetime(readonly=True)
    image_512 = fields.Binary(compute="_compute_image_512", string="Image")
    website_published = fields.Boolean(related="product_tmpl_id.is_published", string="Published")

    _source_unique = models.Constraint("UNIQUE(source_model, source_id)", "An image is indexed once.")

    def _compute_image_512(self):
        for row in self:
            record = self.env[row.source_model].sudo().browse(row.source_id).exists()
            row.image_512 = record[SOURCES[row.source_model][1]] if record else False

    # ------------------------------------------------------------------
    # Settings and status
    # ------------------------------------------------------------------

    @api.model
    def _model_code(self):
        code = self.env["ir.config_parameter"].sudo().get_str(PARAM + "model") or clip.DEFAULT_MODEL
        return code if code in clip.MODELS else clip.DEFAULT_MODEL

    @api.model
    def _clip(self):
        """:raise clip.ModelError: when the model cannot be used on this server"""
        folder = self.env["ir.config_parameter"].sudo().get_str(PARAM + "model_folder") or clip.default_folder()
        return clip.get_model(self._model_code(), folder)

    @api.model
    def _is_ready(self):
        """Packages and model files present, and at least one image indexed."""
        try:
            self._clip()
        except clip.ModelError:
            return False
        cached = _cache.get(self.env.cr.dbname)
        if cached and cached[1]["count"]:
            return True
        return bool(self.sudo().search_count([("embedding", "!=", False), ("model", "=", self._model_code())], limit=1))

    @api.model
    def _status(self):
        counts = dict(self.sudo()._read_group([], ["state"], ["__count"]))
        try:
            self._clip()
            problem = ""
        except clip.ModelError as error:
            problem = str(error)
        cron = self.env.ref("afkary_visual_product_search.ir_cron_visual_index", raise_if_not_found=False)
        return {
            "indexed": counts.get("indexed", 0), "pending": counts.get("pending", 0), "failed": counts.get("failed", 0),
            "products": len(self.sudo().search([("state", "=", "indexed")]).product_tmpl_id),
            "problem": problem,
            "last_run": cron.sudo().lastcall if cron else False,
        }

    # ------------------------------------------------------------------
    # Admin actions and triggers
    # ------------------------------------------------------------------

    @api.model
    def _trigger(self):
        cron = self.env.ref("afkary_visual_product_search.ir_cron_visual_index", raise_if_not_found=False)
        if cron:
            cron.sudo()._trigger()

    @api.model
    def _action_sync(self):
        self._trigger()

    @api.model
    def _action_rebuild(self):
        """Compute every embedding again. Old ones keep answering until replaced."""
        self.sudo().search([]).write({"checksum": False, "attempts": 0})
        self.env["ir.config_parameter"].sudo().set_str(PARAM + "labels", "")
        self._trigger()

    def action_retry(self):
        self.sudo().write({"state": "pending", "attempts": 0, "error": False})
        self._trigger()

    # ------------------------------------------------------------------
    # Background job
    # ------------------------------------------------------------------

    @api.model
    def _cron_index(self):
        try:
            model = self._clip()
        except clip.ModelError as error:
            _logger.warning("Visual search: indexing skipped, %s", error)
            return
        self = self.sudo()
        self._sync_sources()
        self.env["afkary.visual.label"]._ensure(model)
        todo = self.search([
            "|", ("state", "=", "pending"), "&", ("state", "=", "failed"), ("attempts", "<", MAX_ATTEMPTS)])
        cron = self.env["ir.cron"]
        if not todo or not cron._commit_progress(remaining=len(todo)):
            return
        self._embed_names(todo, model)
        cron._commit_progress(0)
        batch_size = self.env["ir.config_parameter"].get_int(PARAM + "batch_size") or 16
        for ids in split_every(min(max(batch_size, 1), 128), todo.ids):
            self.browse(ids)._embed_images(model)
            if not cron._commit_progress(len(ids)):
                return
        _cache.pop(self.env.cr.dbname, None)

    @api.model
    def _indexable_templates(self):
        """Products that some website may show: published, sellable, active, any company."""
        return self.env["product.template"].sudo().with_context(active_test=True).search([
            ("is_published", "=", True), ("sale_ok", "=", True)])

    @api.model
    def _checksums(self, model, ids):
        field = SOURCES[model][0]
        result = {}
        for chunk in split_every(1000, ids):
            for attachment in self.env["ir.attachment"].sudo().search_read(
                    [("res_model", "=", model), ("res_field", "=", field), ("res_id", "in", list(chunk))],
                    ["res_id", "checksum"]):
                result[attachment["res_id"]] = attachment["checksum"]
        return result

    @api.model
    def _signature(self, template):
        names = [template.with_context(lang="en_US").name or "", *map(str, sorted(template.public_categ_ids.ids))]
        return hashlib.sha1("|".join(names).encode()).hexdigest()[:16]

    @api.model
    def _wanted_sources(self):
        """{(model, id): values} of every image to index, without duplicates per product."""
        wanted = {}
        for chunk in split_every(500, self._indexable_templates().ids):
            templates = self.env["product.template"].sudo().browse(chunk)
            variants = templates.product_variant_ids  # active ones
            gallery = templates.product_template_image_ids
            sums = {
                "product.product": self._checksums("product.product", variants.ids),
                "product.image": self._checksums("product.image", gallery.ids),
                "product.template": self._checksums("product.template", templates.ids),
            }
            for template in templates:
                seen, signature = set(), self._signature(template)
                candidates = [
                    *(("product.product", v.id, {"product_id": v.id}) for v in template.product_variant_ids),
                    *(("product.image", image.id, {"ptav_ids": ",".join(map(str, image.attribute_value_ids.ids))})
                      for image in template.product_template_image_ids.sorted("sequence")),
                    ("product.template", template.id, {}),
                ]
                for model, record_id, values in candidates:
                    checksum = sums[model].get(record_id)
                    if not checksum or checksum in seen:
                        continue  # no image, or the same image already listed for this product
                    seen.add(checksum)
                    wanted[model, record_id] = {
                        "product_tmpl_id": template.id, "source_model": model, "source_id": record_id,
                        "checksum": checksum, "signature": signature, "product_id": False, "ptav_ids": False,
                        **values,
                    }
        return wanted

    @api.model
    def _sync_sources(self):
        wanted = self._wanted_sources()
        code = self._model_code()
        existing = self.search([])
        stale = self.browse()
        for row in existing:
            values = wanted.pop((row.source_model, row.source_id), None)
            if values is None:
                stale |= row
                continue
            changed = (
                any(row[key] != (values[key] or False) for key in ("checksum", "signature", "ptav_ids"))
                or row.product_tmpl_id.id != values["product_tmpl_id"]
                or row.product_id.id != (values["product_id"] or False)
            )
            if changed or row.model != code:
                row.write({**values, "state": "pending", "attempts": 0, "error": False})
        if stale:
            _logger.info("Visual search: %s images left the index", len(stale))
            stale.unlink()
        if wanted:
            self.create(list(wanted.values()))
            _logger.info("Visual search: %s new images to index", len(wanted))

    @api.model
    def _embed_names(self, rows, model):
        """Name and categories of each product, read by the model as text."""
        texts = {}
        for template in rows.product_tmpl_id:
            texts[template.id] = vocabulary.PROMPTS["name"][0].format(template.with_context(lang="en_US").name)
        vectors = dict(zip(texts, model.encode_texts(list(texts.values()))))
        for row in rows:
            row.name_embedding = clip.to_text(vectors[row.product_tmpl_id.id])

    def _embed_images(self, model):
        loaded, rows = [], self.browse()
        for row in self:
            record = self.env[row.source_model].browse(row.source_id).exists()
            data = record and record[SOURCES[row.source_model][1]]
            try:
                if not data:
                    raise ValueError("The image no longer exists")
                loaded.append(images.catalogue_image(bytes(data)))
                rows |= row
            except Exception as error:  # noqa: BLE001 - a broken image must not stop the others
                row._fail(error)
        if not rows:
            return
        try:
            vectors = model.encode_images(loaded)
        except Exception as error:  # noqa: BLE001
            for row in rows:
                row._fail(error)
            return
        colors = [(images.dominant_colors(image, vocabulary.PALETTE) or [False])[0] for image in loaded]
        code = self._model_code()
        for row, vector, color in zip(rows, vectors, colors):
            row.write({
                "embedding": clip.to_text(vector), "color": color, "model": code, "state": "indexed",
                "error": False, "indexed_on": fields.Datetime.now(),
            })

    def _fail(self, error):
        _logger.warning("Visual search: image %s of %s not indexed: %s", self.source_id, self.product_tmpl_id.display_name, error)
        self.write({"state": "failed", "error": str(error)[:500], "attempts": self.attempts + 1})

    # ------------------------------------------------------------------
    # Vectors kept in memory for searches
    # ------------------------------------------------------------------

    @api.model
    def _vectors(self):
        """Matrices of the indexed images, rebuilt when the index or the labels change."""
        self = self.sudo()
        code = self._model_code()
        # Images waiting to be indexed again keep answering with their previous embedding.
        domain = Domain("embedding", "!=", False) & Domain("model", "=", code)
        count, last = self._read_group(domain, [], ["__count", "indexed_on:max"])[0]
        labels = self.env["ir.config_parameter"].get_str(PARAM + "labels")
        key = (code, count, str(last), labels)
        cached = _cache.get(self.env.cr.dbname)
        if cached and cached[0] == key:
            return cached[1]
        with _cache_lock:
            start = time.monotonic()
            vectors = self._build_vectors(domain, count)
            _cache[self.env.cr.dbname] = (key, vectors)
        if count:
            _logger.info("Visual search: %s image vectors loaded in %.2fs", count, time.monotonic() - start)
        return vectors

    @api.model
    def _build_vectors(self, domain, count):
        np = clip.np
        empty = {"count": 0}
        if not count or np is None:
            return empty
        rows = self.search_fetch(domain, [
            "product_tmpl_id", "product_id", "ptav_ids", "embedding", "name_embedding", "color"], order="id")
        labels = self.env["afkary.visual.label"]._matrices()
        if "type" not in labels:
            return empty
        images = np.stack([clip.from_text(row.embedding) for row in rows])
        names = np.stack([
            clip.from_text(row.name_embedding) if row.name_embedding else np.zeros(images.shape[1], np.float32)
            for row in rows])
        types = labels["type"]
        profile = WEIGHTS["image"] * softmax(images @ types["matrix"].T)
        profile += WEIGHTS["name"] * softmax(names @ types["matrix"].T)
        # Categories of each product, as the shop named them.
        category_profile = self.env["afkary.visual.label"]._category_types()
        categories = {template.id: template.public_categ_ids.ids for template in rows.product_tmpl_id}
        for index, row in enumerate(rows):
            known = [category_profile[c] for c in categories[row.product_tmpl_id.id] if c in category_profile]
            profile[index] += WEIGHTS["category"] * (np.mean(known, axis=0) if known else profile[index] / (1 - WEIGHTS["category"]))
        # Products are never people or landscapes: what is left is shared among real kinds.
        negatives = [i for i, key in enumerate(types["keys"]) if key in vocabulary.NEGATIVE_TYPES]
        profile[:, negatives] = 0
        profile /= profile.sum(axis=1, keepdims=True)
        sold = profile.max(axis=0)  # how strongly the shop sells each kind of object
        return {
            "count": len(rows),
            "images": images,
            "profile": profile,
            "sold": sold,
            "template_ids": np.array([row.product_tmpl_id.id for row in rows]),
            "product_ids": [row.product_id.id or None for row in rows],
            "ptav_ids": [[int(x) for x in (row.ptav_ids or "").split(",") if x] for row in rows],
            "colors": [row.color or "" for row in rows],
            "categories": categories,
            "labels": labels,
        }


def softmax(logits, scale=100.0):
    np = clip.np
    logits = logits * scale
    logits -= logits.max(axis=-1, keepdims=True)
    values = np.exp(logits)
    return values / values.sum(axis=-1, keepdims=True)
