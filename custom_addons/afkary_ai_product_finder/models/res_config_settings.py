from odoo import fields, models
from odoo.exceptions import UserError

from .afkary_ai_provider import ProviderError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    afk_ai_enabled = fields.Boolean(related="website_id.afk_ai_enabled", readonly=False)
    afk_ai_provider = fields.Selection(related="website_id.afk_ai_provider", readonly=False)
    afk_ai_api_key = fields.Char(related="website_id.afk_ai_api_key", readonly=False)
    afk_ai_model = fields.Char(related="website_id.afk_ai_model", readonly=False)
    afk_ai_daily_limit = fields.Integer(related="website_id.afk_ai_daily_limit", readonly=False)
    afk_ai_max_results = fields.Integer(related="website_id.afk_ai_max_results", readonly=False)
    afk_ai_threshold = fields.Integer(related="website_id.afk_ai_threshold", readonly=False)
    afk_ai_recommend = fields.Boolean(related="website_id.afk_ai_recommend", readonly=False)
    afk_ai_memory = fields.Boolean(related="website_id.afk_ai_memory", readonly=False)

    def action_afk_ai_texts(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("AI Product Finder Texts"),
            "res_model": "website",
            "res_id": self.website_id.id,
            "view_mode": "form",
            "views": [(self.env.ref("afkary_ai_product_finder.website_view_form_ai_texts").id, "form")],
            "target": "new",
        }

    def action_afk_ai_test(self):
        """One small, paid request to check the saved key and model."""
        self.ensure_one()
        website = self.website_id.with_context(website_id=self.website_id.id)
        provider = self.env["afkary.ai.provider"]
        if not website.sudo().afk_ai_api_key:
            raise UserError(self.env._("Enter the API key and save the settings first."))
        try:
            answer = provider._interpret(
                website, "a blue vase under 5 KWD", {}, {"categories": [], "values": {}, "words": []})
        except ProviderError as error:
            raise UserError(self.env._("The AI provider did not answer: %s", error)) from error
        provider._resume(website)
        understood = answer.get("price_max") == 5
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success" if understood else "warning",
                "message": self.env._("The AI provider answered correctly.") if understood else self.env._(
                    "The AI provider answered, but did not understand a simple request. Try another model."),
            },
        }
