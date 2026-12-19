import hashlib
import hmac
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain

from ..tools import vocabulary

RETENTION_DAYS = 365
QUERY_HOURS = 24  # how long filters and "load more" work on a search
RATE_MINUTES = 10
MAX_MESSAGE = 200
_PRIVATE = re.compile(r"\S+@\S+|\+?\d[\d\s-]{6,}\d")
TOP = 10


def _selection(words):
    return [(key, values[1]) for key, values in words.items()]


class AfkaryVisualSearch(models.Model):
    """One photo search. The photo itself is never stored.

    For a day, the search keeps the photo's vector (a list of numbers from which
    the photo cannot be rebuilt) and the products found, so that the customer
    can filter and see more without sending the photo again. After that, only
    the statistics remain: no customer, session or IP address.
    """

    _name = "afkary.visual.search"
    _description = "Visual search"
    _order = "id desc"
    _rec_name = "product_type"

    token = fields.Char(readonly=True, index=True, copy=False, groups="base.group_system")
    client_hash = fields.Char(readonly=True, index=True, groups="base.group_system")
    website_id = fields.Many2one("website", readonly=True, index=True, ondelete="cascade")
    lang = fields.Char(string="Language", readonly=True)
    source = fields.Selection([("upload", "Uploaded photo"), ("camera", "Camera")], readonly=True)
    mode = fields.Selection([("similar", "Similar products"), ("exact", "Exact product")], readonly=True)
    message = fields.Char(string="Customer's words", readonly=True)
    provider = fields.Selection(
        [("local", "Local model"), ("cloud", "Local model and AI provider"), ("cloud_failed", "Local model (AI provider failed)")],
        string="Recognised by", readonly=True)
    product_type = fields.Selection(_selection(vocabulary.TYPES), string="Kind of Object", readonly=True, index=True)
    product_type_text = fields.Char(string="Described as", readonly=True, help="Kind of object named by the AI provider")
    color = fields.Selection(_selection(vocabulary.COLORS), string="Colour", readonly=True)
    material = fields.Selection(_selection(vocabulary.MATERIALS), readonly=True)
    category_id = fields.Many2one("product.public.category", string="Closest Category", readonly=True, ondelete="set null")
    result_count = fields.Integer(string="Products Found", readonly=True, aggregator="avg")
    exact_count = fields.Integer(string="Exact Matches", readonly=True, aggregator="avg")
    no_match = fields.Boolean(readonly=True, index=True, help="No product looked enough like the photo")
    unrelated = fields.Boolean(string="Not a Product", readonly=True, help="The photo shows a person, an animal, a landscape...")
    top_score = fields.Integer(string="Best Match Score", readonly=True, aggregator="avg")
    duration_ms = fields.Integer(string="Duration (ms)", readonly=True, aggregator="avg")
    quality = fields.Char(string="Photo Quality Issues", readonly=True)
    vector = fields.Text(readonly=True, prefetch=False, groups="base.group_system")
    analysis = fields.Json(readonly=True, groups="base.group_system")
    candidates = fields.Json(readonly=True, groups="base.group_system")
    event_ids = fields.One2many("afkary.visual.event", "search_id", readonly=True)
    view_count = fields.Integer(string="Products Opened", compute="_compute_events")
    cart_count = fields.Integer(string="Added to Cart", compute="_compute_events")

    @api.depends("event_ids")
    def _compute_events(self):
        for search in self:
            search.view_count = len(search.event_ids.filtered(lambda e: e.type == "view"))
            search.cart_count = len(search.event_ids.filtered(lambda e: e.type == "cart"))

    @api.model
    def _hash(self, value):
        secret = self.env["ir.config_parameter"].sudo().get_str("database.secret")
        return hmac.new(secret.encode(), (value or "").encode(), hashlib.sha256).hexdigest()[:24]

    @api.model
    def _recent_count(self, website, client_hash):
        since = fields.Datetime.now() - timedelta(minutes=RATE_MINUTES)
        return self.sudo().search_count([
            ("website_id", "=", website.id), ("client_hash", "=", client_hash), ("create_date", ">=", since)])

    @api.model
    def _find(self, token, allowed):
        """The search with this token, if it is one of this visitor's (``allowed``) and still kept."""
        if not isinstance(token, str) or not re.fullmatch(r"[\w-]{20,64}", token) or token not in allowed:
            return self.browse()
        since = fields.Datetime.now() - timedelta(hours=QUERY_HOURS)
        return self.sudo().search([
            ("token", "=", token), ("create_date", ">=", since),
            ("website_id", "=", self.env.website.id)], limit=1)

    @api.model
    def _clean_message(self, message):
        return _PRIVATE.sub("***", message or "")[:MAX_MESSAGE]

    @api.autovacuum
    def _gc_visual_searches(self):
        now = fields.Datetime.now()
        expired = self.sudo().search([
            ("create_date", "<", now - timedelta(hours=QUERY_HOURS)), ("token", "!=", False)])
        expired.write({"token": False, "client_hash": False, "vector": False,
                       "analysis": False, "candidates": False})
        limit = now - timedelta(days=RETENTION_DAYS)
        self.sudo().search([("create_date", "<", limit)]).unlink()
        self.env["afkary.visual.event"].sudo().search([("create_date", "<", limit)]).unlink()


class AfkaryVisualEvent(models.Model):
    """A product opened or added to the cart from a visual search."""

    _name = "afkary.visual.event"
    _description = "Visual search: product action"
    _order = "id desc"
    _rec_name = "product_tmpl_id"

    search_id = fields.Many2one("afkary.visual.search", readonly=True, index=True, ondelete="cascade")
    type = fields.Selection([("view", "Opened"), ("cart", "Added to cart")], required=True, readonly=True, index=True)
    product_tmpl_id = fields.Many2one(
        "product.template", string="Product", required=True, readonly=True, index=True, ondelete="cascade")
    quantity = fields.Float(readonly=True)
    score = fields.Integer(string="Match Score", readonly=True, aggregator="avg")
    order_id = fields.Many2one("sale.order", readonly=True, index="btree_not_null", ondelete="set null")
    order_state = fields.Selection(related="order_id.state", string="Order Status")
    website_id = fields.Many2one("website", readonly=True, index=True, ondelete="cascade")
    product_type = fields.Selection(related="search_id.product_type", store=True)

    @api.model
    def _log(self, search, type_, template, quantity=0, order=None):
        score = next((c["score"] for c in search.sudo().candidates or [] if c["template_id"] == template.id), 0)
        return self.sudo().create({
            "search_id": search.id, "type": type_, "product_tmpl_id": template.id, "quantity": quantity,
            "score": score, "order_id": order.id if order else False, "website_id": search.website_id.id,
        })


class AfkaryVisualOverview(models.TransientModel):
    _name = "afkary.visual.overview"
    _description = "Visual search overview"

    period = fields.Selection(
        [("7", "Last 7 days"), ("30", "Last 30 days"), ("90", "Last 90 days"), ("365", "Last 365 days")],
        default="30", required=True)
    website_id = fields.Many2one("website", default=lambda self: self.env["website"].search([], limit=1))
    search_count = fields.Integer(string="Visual Searches", compute="_compute_figures")
    no_match_count = fields.Integer(string="Searches with no match", compute="_compute_figures")
    exact_count = fields.Integer(string="Searches with an exact match", compute="_compute_figures")
    camera_count = fields.Integer(string="Photos taken with the camera", compute="_compute_figures")
    view_count = fields.Integer(string="Products opened", compute="_compute_figures")
    cart_count = fields.Integer(string="Units added to cart", compute="_compute_figures")
    order_count = fields.Integer(string="Orders with a visually found product", compute="_compute_figures")
    conversion_rate = fields.Float(
        compute="_compute_figures",
        help="Visual searches followed by a confirmed order of a product they found")
    top_html = fields.Html(compute="_compute_figures", sanitize=False)

    def _compute_display_name(self):
        self.display_name = self.env._("Visual Search")

    @api.depends("period", "website_id")
    def _compute_figures(self):
        Search, Event = self.env["afkary.visual.search"], self.env["afkary.visual.event"]
        for overview in self:
            since = fields.Datetime.now() - timedelta(days=int(overview.period or 30))
            domain = Domain("create_date", ">=", since)
            if overview.website_id:
                domain &= Domain("website_id", "=", overview.website_id.id)
            views, carts = domain & Domain("type", "=", "view"), domain & Domain("type", "=", "cart")
            confirmed = Event.sudo()._read_group(
                carts & Domain("order_id.state", "=", "sale"), [], ["order_id:count_distinct", "search_id:count_distinct"])[0]
            searches = Search.search_count(domain)
            overview.update({
                "search_count": searches,
                "no_match_count": Search.search_count(domain & Domain("no_match", "=", True)),
                "exact_count": Search.search_count(domain & Domain("exact_count", ">", 0)),
                "camera_count": Search.search_count(domain & Domain("source", "=", "camera")),
                "view_count": Event.search_count(views),
                "cart_count": Event._read_group(carts, [], ["quantity:sum"])[0][0] or 0,
                "order_count": confirmed[0],
                "conversion_rate": confirmed[1] / searches if searches else 0,
            })
            no_match = domain & Domain("no_match", "=", True)
            overview.top_html = self.env["ir.qweb"]._render("afkary_visual_product_search.overview_tables", {"tables": [
                (self.env._("Most identified kinds of objects"),
                 overview._top(Search, domain & Domain("product_type", "!=", False), "product_type")),
                (self.env._("Most searched categories"),
                 overview._top(Search, domain & Domain("category_id", "!=", False), "category_id")),
                (self.env._("Searched but not found (missing products?)"),
                 overview._top(Search, no_match & Domain("product_type", "!=", False), "product_type")),
                (self.env._("Most opened products"), overview._top(Event, views, "product_tmpl_id")),
                (self.env._("Most added to cart"), overview._top(Event, carts, "product_tmpl_id", "quantity:sum")),
            ]})

    @api.model
    def _top(self, model, domain, field, measure="__count"):
        groups = model._read_group(domain, [field], [measure], order=f"{measure} desc", limit=TOP)
        selection = dict(model._fields[field]._description_selection(self.env)) if model._fields[field].type == "selection" else {}
        return [
            (selection.get(key, key) if isinstance(key, str) else key.sudo().display_name, int(value))
            for key, value in groups]
