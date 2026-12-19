from odoo import models
from odoo.fields import Domain

PANEL_CATEGORY_LIMIT = 8


class Website(models.Model):
    _inherit = "website"

    def _get_product_sort_mapping(self):
        """Offer "Best Selling" in the shop's Sort By menu, after Newest Arrivals."""
        mapping = list(super()._get_product_sort_mapping())
        position = next(
            (i for i, (order, _label) in enumerate(mapping, 1) if order == "publish_date desc"),
            len(mapping),
        )
        mapping.insert(position, ("afk_units_sold desc", self.env._("Best Selling")))
        return mapping

    def _afk_search_categories(self, limit=PANEL_CATEGORY_LIMIT):
        """Top-level shop categories of this website that have published products."""
        self.ensure_one()
        return self.env["product.public.category"].search(
            Domain("parent_id", "=", False)
            & Domain(self.website_domain())
            & Domain("has_published_products", "=", True),
            order="sequence, name, id",
            limit=limit,
        )
