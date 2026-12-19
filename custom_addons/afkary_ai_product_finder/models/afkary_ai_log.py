import re
from datetime import timedelta

from odoo import api, fields, models

RETENTION_DAYS = 365
MAX_MESSAGE = 200
# Customers may type their phone number or email in a chat box: never keep them.
_PRIVATE = re.compile(r"\S+@\S+|\+?\d[\d\s-]{6,}\d")


class AfkaryAiSearch(models.Model):
    """One message sent to the assistant. No customer, session or IP address."""

    _name = "afkary.ai.search"
    _description = "AI product finder message"
    _order = "id desc"
    _rec_name = "message"

    message = fields.Char(readonly=True)
    conversation = fields.Char(readonly=True, index=True, help="Random code shared by the messages of one visit")
    website_id = fields.Many2one("website", readonly=True, index=True, ondelete="cascade")
    lang = fields.Char(string="Language", readonly=True)
    intent = fields.Selection(
        [
            ("search", "Search"), ("pick", "Question on results"), ("add_to_cart", "Add to cart"),
            ("compare", "Comparison"), ("similar", "Similar products"), ("related", "Accessories"), ("chat", "Other"),
        ],
        readonly=True,
    )
    source = fields.Selection(
        [("ai", "AI"), ("ai_cached", "AI (remembered answer)"), ("rules", "Keyword search")],
        string="Understood by", readonly=True, index=True,
    )
    result_count = fields.Integer(string="Products Found", readonly=True, aggregator="avg")
    no_match = fields.Boolean(readonly=True, index=True, help="No product matched the request exactly")
    keyword_ids = fields.One2many("afkary.ai.keyword", "search_id", readonly=True)

    @api.model
    def _log(self, website, conversation, message, intent, source, results):
        """Record a message; ``results`` is ``[(keyword, category, exact count)]``."""
        is_search = intent == "search"
        count = sum(result[2] for result in results)
        return self.sudo().create({
            "message": _PRIVATE.sub("***", message)[:MAX_MESSAGE],
            "conversation": conversation,
            "website_id": website.id,
            "lang": self.env.lang,
            "intent": intent,
            "source": source,
            "result_count": count,
            "no_match": is_search and not all(result[2] for result in results),
            "keyword_ids": [fields.Command.create({
                "name": _PRIVATE.sub("***", keyword)[:80], "category_id": category.id, "no_match": not found,
            }) for keyword, category, found in results if keyword or category],
        })

    @api.model
    def _ai_calls_today(self, website):
        today = fields.Datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        return self.sudo().search_count([
            ("website_id", "=", website.id), ("source", "=", "ai"), ("create_date", ">=", today)])

    @api.autovacuum
    def _gc_old_records(self):
        limit_date = fields.Datetime.now() - timedelta(days=RETENTION_DAYS)
        self.sudo().search([("create_date", "<", limit_date)]).unlink()
        self.env["afkary.ai.event"].sudo().search([("create_date", "<", limit_date)]).unlink()


class AfkaryAiKeyword(models.Model):
    """A product asked for in a message: one message may ask for several."""

    _name = "afkary.ai.keyword"
    _description = "AI product finder keyword"
    _order = "id desc"

    search_id = fields.Many2one("afkary.ai.search", required=True, readonly=True, index=True, ondelete="cascade")
    name = fields.Char(string="Keyword", readonly=True, index=True)
    category_id = fields.Many2one("product.public.category", readonly=True, index=True, ondelete="set null")
    no_match = fields.Boolean(readonly=True)
    website_id = fields.Many2one(related="search_id.website_id", store=True, index=True)


class AfkaryAiEvent(models.Model):
    """A product opened or added to the cart from the assistant."""

    _name = "afkary.ai.event"
    _description = "AI product finder product action"
    _order = "id desc"
    _rec_name = "product_tmpl_id"

    type = fields.Selection([("view", "Viewed"), ("cart", "Added to cart")], required=True, readonly=True, index=True)
    product_tmpl_id = fields.Many2one(
        "product.template", string="Product", required=True, readonly=True, index=True, ondelete="cascade")
    quantity = fields.Float(readonly=True)
    order_id = fields.Many2one("sale.order", readonly=True, index="btree_not_null", ondelete="set null")
    order_state = fields.Selection(related="order_id.state", string="Order Status")
    conversation = fields.Char(readonly=True, index=True)
    website_id = fields.Many2one("website", readonly=True, index=True, ondelete="cascade")

    @api.model
    def _log(self, website, conversation, type_, template, quantity=0, order=None):
        return self.sudo().create({
            "type": type_, "product_tmpl_id": template.id, "quantity": quantity,
            "order_id": order.id if order else False, "conversation": conversation, "website_id": website.id,
        })
