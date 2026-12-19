from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain

TOP = 10


class AfkaryAiOverview(models.TransientModel):
    _name = "afkary.ai.overview"
    _description = "AI product finder overview"

    period = fields.Selection(
        [("7", "Last 7 days"), ("30", "Last 30 days"), ("90", "Last 90 days"), ("365", "Last 365 days")],
        default="30", required=True,
    )
    website_id = fields.Many2one("website", default=lambda self: self.env["website"].search([], limit=1))
    search_count = fields.Integer(string="Messages", compute="_compute_figures")
    conversation_count = fields.Integer(string="Conversations", compute="_compute_figures")
    ai_count = fields.Integer(string="Paid AI requests", compute="_compute_figures")
    no_match_count = fields.Integer(string="Searches with no match", compute="_compute_figures")
    view_count = fields.Integer(string="Products opened", compute="_compute_figures")
    cart_count = fields.Integer(string="Units added to cart", compute="_compute_figures")
    order_count = fields.Integer(string="Assisted orders", compute="_compute_figures")
    conversion_rate = fields.Float(
        compute="_compute_figures",
        help="Conversations in which a product was added to the cart and the order was confirmed",
    )
    top_html = fields.Html(compute="_compute_figures", sanitize=False)

    def _compute_display_name(self):
        self.display_name = self.env._("AI Product Finder")

    @api.depends("period", "website_id")
    def _compute_figures(self):
        Search, Keyword, Event = (
            self.env[name] for name in ("afkary.ai.search", "afkary.ai.keyword", "afkary.ai.event"))
        for overview in self:
            since = fields.Datetime.now() - timedelta(days=int(overview.period or 30))
            domain = Domain("create_date", ">=", since)
            if overview.website_id:
                domain &= Domain("website_id", "=", overview.website_id.id)
            searches = domain & Domain("intent", "=", "search")
            views, carts = domain & Domain("type", "=", "view"), domain & Domain("type", "=", "cart")
            # Website managers may have no access to orders: only their number is shown.
            confirmed = Event.sudo()._read_group(
                carts & Domain("order_id.state", "=", "sale"), [],
                ["order_id:count_distinct", "conversation:count_distinct"])[0]
            conversations = Search._read_group(domain, [], ["conversation:count_distinct"])[0][0]
            overview.update({
                "search_count": Search.search_count(domain),
                "conversation_count": conversations,
                "ai_count": Search.search_count(domain & Domain("source", "=", "ai")),
                "no_match_count": Search.search_count(searches & Domain("no_match", "=", True)),
                "view_count": Event.search_count(views),
                "cart_count": Event._read_group(carts, [], ["quantity:sum"])[0][0] or 0,
                "order_count": confirmed[0],
                "conversion_rate": confirmed[1] / conversations if conversations else 0,
            })
            named = domain & Domain("name", "not in", (False, ""))
            overview.top_html = self.env["ir.qweb"]._render("afkary_ai_product_finder.overview_tables", {"tables": [
                (self.env._("Most searched"), overview._top(Keyword, named, "name")),
                (self.env._("Searched with no exact match"),
                 overview._top(Keyword, named & Domain("no_match", "=", True), "name")),
                (self.env._("Most requested categories"),
                 overview._top(Keyword, domain & Domain("category_id", "!=", False), "category_id")),
                (self.env._("Most viewed products"), overview._top(Event, views, "product_tmpl_id")),
                (self.env._("Most added to cart"), overview._top(Event, carts, "product_tmpl_id", "quantity:sum")),
            ]})

    @api.model
    def _top(self, model, domain, field, measure="__count"):
        groups = model._read_group(domain, [field], [measure], order=f"{measure} desc", limit=TOP)
        return [(key if isinstance(key, str) else key.sudo().display_name, int(value)) for key, value in groups]
