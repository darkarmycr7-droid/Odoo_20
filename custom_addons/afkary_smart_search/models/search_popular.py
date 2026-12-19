from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class AfkarySearchPopular(models.Model):
    _name = "afkary.search.popular"
    _description = "Popular search link"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    name = fields.Char(string="Label", required=True, translate=True)
    url = fields.Char(
        string="Link",
        help="A page of this website, e.g. /shop?order=publish_date+desc or "
        "/shop/category/kitchen-3. To run a search, use /shop?search=your+words.",
    )
    category_id = fields.Many2one(
        "product.public.category",
        string="Category",
        ondelete="cascade",
        help="Opens this shop category instead of the link. Hidden from customers while the "
        "category has no published products.",
    )
    date_from = fields.Date(string="Show From", help="Leave empty for no start date.")
    date_to = fields.Date(string="Show Until", help="Last day shown. Leave empty for no end date.")
    repeat_yearly = fields.Boolean(
        string="Every Year",
        help="Show it between the same days every year. Do not use it for Ramadan and Eid: "
        "their dates move, so update them each year.",
    )
    website_id = fields.Many2one(
        "website", ondelete="cascade", help="Leave empty to show it on every website."
    )

    # "name" is required, so this also runs when neither field is given.
    @api.constrains("name", "url", "category_id")
    def _check_url(self):
        for link in self:
            if link.category_id:
                continue
            url = (link.url or "").strip()
            if not url.startswith("/") or url.startswith("//"):
                raise ValidationError(self.env._(
                    "The link must be a page of this website and start with a single '/'."
                ))

    @api.constrains("date_from", "date_to", "repeat_yearly")
    def _check_dates(self):
        for link in self:
            start, end = link.date_from, link.date_to
            if start and end and end < start:
                raise ValidationError(self.env._("The end date must be after the start date."))
            if link.repeat_yearly and not (start and end and end - start < timedelta(days=365)):
                raise ValidationError(self.env._(
                    "A link shown every year needs a start and an end date less than a year apart."
                ))

    def _is_in_season(self, today):
        self.ensure_one()
        start, end = self.date_from, self.date_to
        if self.repeat_yearly:
            start, end, today = ((day.month, day.day) for day in (start, end, today))
            if start > end:  # over New Year, e.g. 1 November to 28 February
                return today >= start or today <= end
        return (not start or start <= today) and (not end or today <= end)

    @api.model
    def _get_for_website(self, website):
        """[{'label', 'url'}] of the links to show today on ``website``, in the current language."""
        today = fields.Date.context_today(self)
        links = self.sudo().search(
            ["|", ("website_id", "=", False), ("website_id", "=", website.id)]
        ).filtered(lambda link: link._is_in_season(today))
        # Only categories the visitor can open and that are not empty.
        categories = website.env["product.public.category"].search(
            Domain("id", "in", links.category_id.ids)
            & Domain(website.website_domain())
            & Domain("has_published_products", "=", True)
        )
        category_urls = {category.id: category.website_url for category in categories}
        result = {}
        for link in links:
            url = category_urls.get(link.category_id.id) if link.category_id else link.url
            if url:
                # One entry per page: two seasons may share a category.
                result.setdefault(url, {"label": link.name, "url": url})
        return list(result.values())
