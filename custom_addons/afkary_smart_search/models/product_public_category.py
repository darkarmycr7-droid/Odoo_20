from odoo import api, fields, models
from odoo.fields import Domain

from ..tools import normalize_text
from .product_template import _installed_lang_codes, afk_key_domain


class ProductPublicCategory(models.Model):
    _inherit = "product.public.category"

    afk_search_key = fields.Char(
        string="Search Key",
        compute="_compute_afk_search_key",
        store=True,
        index="trigram",
        readonly=True,
        copy=False,
        help="Normalized category names in every installed language (Afkary smart search).",
    )

    @api.depends("name")
    def _compute_afk_search_key(self):
        langs = _installed_lang_codes(self.env)
        for category in self:
            names = [normalize_text(category.with_context(lang=lang).name) for lang in langs]
            category.afk_search_key = " | ".join(dict.fromkeys(n for n in names if n)) or False

    @api.model
    def _search_get_detail(self, website, order, options):
        detail = super()._search_get_detail(website, order, options)
        native_extra = detail.get("search_extra")

        def extra(env, search_term):
            domain = afk_key_domain(env, "afk_search_key", search_term)
            if native_extra:
                domain = Domain.OR([domain, native_extra(env, search_term)])
            return domain

        detail["search_extra"] = extra
        # Suggested categories are listed before matching products.
        detail["sequence"] = 10
        return detail
