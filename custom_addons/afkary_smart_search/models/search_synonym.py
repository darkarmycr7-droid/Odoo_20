from odoo import api, fields, models
from odoo.exceptions import ValidationError

from ..tools import normalize_text


class AfkarySearchSynonym(models.Model):
    _name = "afkary.search.synonym"
    _description = "Search synonym group"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    terms = fields.Char(
        required=True,
        help="Words or short phrases that mean the same thing, separated by commas, "
        "for example: bottle, قارورة, زجاجة. A search for any of them also finds "
        "products matching the others.",
    )
    term_count = fields.Integer(compute="_compute_term_count")

    @api.depends("terms")
    def _compute_term_count(self):
        for group in self:
            group.term_count = len(group._split_terms())

    def _split_terms(self):
        self.ensure_one()
        seen = []
        for raw in (self.terms or "").replace("،", ",").split(","):
            norm = normalize_text(raw)
            if norm and norm not in seen:
                seen.append(norm)
        return seen

    @api.constrains("terms")
    def _check_terms(self):
        for group in self:
            if len(group._split_terms()) < 2:
                raise ValidationError(self.env._(
                    "A synonym group needs at least two different words, separated by commas."
                ))

    @api.model
    @api.ormcache()
    def _get_synonym_map(self):
        """{normalized word: tuple of its normalized synonyms} for active groups."""
        mapping = {}
        for group in self.sudo().search([]):
            words = group._split_terms()
            for word in words:
                others = mapping.setdefault(word, [])
                others.extend(w for w in words if w != word and w not in others)
        return {word: tuple(others) for word, others in mapping.items()}

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env.transaction.invalidate_ormcache()
        return records

    def write(self, vals):
        res = super().write(vals)
        self.env.transaction.invalidate_ormcache()
        return res

    def unlink(self):
        res = super().unlink()
        self.env.transaction.invalidate_ormcache()
        return res
