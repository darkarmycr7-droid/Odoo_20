from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_amount


class Website(models.Model):
    _inherit = "website"

    afk_ai_enabled = fields.Boolean(string="AI Product Finder")
    afk_ai_provider = fields.Selection(
        selection=lambda self: self.env["afkary.ai.provider"]._get_providers(),
        string="AI Provider", default="none", required=True,
    )
    afk_ai_api_key = fields.Char(string="AI API Key", groups="base.group_system", copy=False)
    afk_ai_model = fields.Char(string="AI Model")
    afk_ai_daily_limit = fields.Integer(
        string="AI Requests per Day", default=500,
        help="Past this number, the keyword search answers until the next day. 0 means no limit.",
    )
    afk_ai_max_results = fields.Integer(string="Products per Search", default=12)
    afk_ai_threshold = fields.Integer(
        string="Relevance Threshold", default=30,
        help="0 to 100. Products below it are left out. 40 is a word found only in a description, "
        "60 in a category, 100 in the name of the product.",
    )
    afk_ai_recommend = fields.Boolean(string="Recommendations", default=True)
    afk_ai_memory = fields.Boolean(string="Conversation Memory", default=True)
    afk_ai_welcome = fields.Char(string="AI Welcome Message", translate=True)
    afk_ai_suggestions = fields.Text(string="AI Suggested Questions", translate=True, help="One per line")

    @api.constrains("afk_ai_max_results", "afk_ai_threshold", "afk_ai_daily_limit")
    def _check_afk_ai_numbers(self):
        for website in self:
            if not 1 <= website.afk_ai_max_results <= 48:
                raise ValidationError(self.env._("Products per search must be between 1 and 48."))
            if not 0 <= website.afk_ai_threshold <= 100:
                raise ValidationError(self.env._("The relevance threshold must be between 0 and 100."))
            if website.afk_ai_daily_limit < 0:
                raise ValidationError(self.env._("The number of AI requests per day cannot be negative."))

    def write(self, vals):
        if {"afk_ai_provider", "afk_ai_api_key", "afk_ai_model"} & vals.keys():
            for website in self:
                self.env["afkary.ai.provider"]._resume(website)
        return super().write(vals)

    def _is_afk_ai_enabled(self):
        self.ensure_one()
        return self.sudo().afk_ai_enabled and self.has_ecommerce_access()

    def _get_afk_ai_welcome(self):
        return self.afk_ai_welcome or self.env._(
            "Tell us what you're looking for. Our AI shopping assistant will help you find it.")

    def _get_afk_ai_suggestions(self):
        """Questions offered to start: the shop's own, or made from its real categories."""
        if lines := [line.strip() for line in (self.afk_ai_suggestions or "").splitlines() if line.strip()]:
            return lines[:6]
        _ = self.env._
        counts = {c["id"]: c["count"] for c in self.env["afkary.ai.finder"]._vocabulary()["categories"]}
        top = sorted(filter(counts.get, counts), key=lambda category_id: -counts[category_id])[:2]
        budget = format_amount(self.env, 5, self.currency_id)
        return [
            *(_("Show me %s", c.name) for c in self.env["product.public.category"].browse(top).exists()),
            _("Find the best-selling products"),
            _("Something under %s", budget),
        ]
