"""Words the image model compares photos with: kinds of objects, colours,
materials, styles, and the shop's own categories.

Their embeddings are computed by the indexing job (the only place where the
text part of the model is loaded) and stored here, so a search only needs the
image part of the model.
"""

import hashlib
import logging
import threading

from odoo import api, fields, models

from ..tools import clip, vocabulary

_logger = logging.getLogger(__name__)

PARAM = "afkary_visual_search.labels"
_cache = {}  # (database name, fingerprint): matrices
_lock = threading.Lock()


class AfkaryVisualLabel(models.Model):
    _name = "afkary.visual.label"
    _description = "Visual search: recognised words"
    _order = "kind, key"

    kind = fields.Selection(
        [("type", "Kind of object"), ("color", "Colour"), ("material", "Material"), ("style", "Shape and design"),
         ("category", "Shop category")], required=True, readonly=True)
    key = fields.Char(required=True, readonly=True)
    category_id = fields.Many2one("product.public.category", readonly=True, ondelete="cascade")
    embedding = fields.Text(readonly=True)

    @api.model
    def _fingerprint(self):
        categories = self.env["product.public.category"].sudo().with_context(lang="en_US").search([])
        names = "|".join(f"{c.id}:{c.name}" for c in categories.sorted("id"))
        catalogue = hashlib.sha1(names.encode()).hexdigest()[:12]
        return f"{self.env['afkary.visual.index']._model_code()}:{vocabulary.fingerprint()}:{catalogue}"

    @api.model
    def _ensure(self, model):
        """Compute the labels again when the words or the shop's categories changed."""
        self = self.sudo()
        fingerprint = self._fingerprint()
        if self.env["ir.config_parameter"].get_str(PARAM) == fingerprint and self.search_count([]):
            return
        entries = []  # (kind, key, category id, prompts)
        for kind, words in vocabulary.VOCABULARIES.items():
            for key, (noun, _en, _ar) in words.items():
                entries.append((kind, key, False, [p.format(noun) for p in vocabulary.PROMPTS[kind]]))
        categories = self.env["product.public.category"].with_context(lang="en_US").search([])
        for category in categories:
            entries.append(("category", str(category.id), category.id,
                            [p.format(category.name) for p in vocabulary.PROMPTS["category"]]))
        texts = [prompt for entry in entries for prompt in entry[3]]
        vectors = model.encode_texts(texts)
        values, start = [], 0
        for kind, key, category_id, prompts in entries:
            mean = vectors[start:start + len(prompts)].mean(axis=0)  # several phrasings, one meaning
            start += len(prompts)
            values.append({
                "kind": kind, "key": key, "category_id": category_id,
                "embedding": clip.to_text(mean / max(float(clip.np.linalg.norm(mean)), 1e-12)),
            })
        self.search([]).unlink()
        self.create(values)
        self.env["ir.config_parameter"].set_str(PARAM, fingerprint)
        _logger.info("Visual search: %s labels computed", len(values))

    @api.model
    def _matrices(self):
        """{kind: {"keys": [...], "matrix": array}}; category keys are category ids."""
        fingerprint = self.env["ir.config_parameter"].sudo().get_str(PARAM)
        key = (self.env.cr.dbname, fingerprint)
        if key in _cache:
            return _cache[key]
        with _lock:
            result = {}
            for label in self.sudo().search([], order="kind, id"):
                group = result.setdefault(label.kind, {"keys": [], "vectors": []})
                group["keys"].append(int(label.key) if label.kind == "category" else label.key)
                group["vectors"].append(clip.from_text(label.embedding))
            for group in result.values():
                group["matrix"] = clip.np.stack(group.pop("vectors"))
            _cache.clear()
            _cache[key] = result
        return result

    @api.model
    def _best(self, kind, vectors):
        labels = self._matrices().get(kind)
        if not labels:
            return [""] * len(vectors)
        return [labels["keys"][i] for i in (vectors @ labels["matrix"].T).argmax(axis=1)]

    @api.model
    def _category_types(self):
        """{category id: how much each kind of object fits the category's name}."""
        from .visual_index import softmax
        labels = self._matrices()
        if "category" not in labels or "type" not in labels:
            return {}
        scores = softmax(labels["category"]["matrix"] @ labels["type"]["matrix"].T)
        return dict(zip(labels["category"]["keys"], scores))
