from odoo import api, fields, models

P = "afkary_product_alerts."


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    afk_pa_price_drop_enabled = fields.Boolean("Price Drop Alerts", config_parameter=P + "price_drop_enabled", default=True)
    afk_pa_back_in_stock_enabled = fields.Boolean("Back-in-Stock Alerts", config_parameter=P + "back_in_stock_enabled", default=True)
    afk_pa_email_enabled = fields.Boolean("Email Notifications", config_parameter=P + "email_enabled", default=True)
    afk_pa_website_enabled = fields.Boolean("Website Notifications", config_parameter=P + "website_enabled", default=True)
    afk_pa_whatsapp_enabled = fields.Boolean("WhatsApp Notifications", config_parameter=P + "whatsapp_enabled")
    afk_pa_digest_enabled = fields.Boolean("Weekly Deal Digest", config_parameter=P + "digest_enabled", default=True)
    afk_pa_guest_confirmation = fields.Boolean("Confirm Guest Emails", config_parameter=P + "guest_confirmation", default=True)
    afk_pa_show_card_bell = fields.Boolean("Bell on Product Cards", config_parameter=P + "show_card_bell", default=True)
    afk_pa_show_price_history = fields.Boolean("Price History Chart", config_parameter=P + "show_price_history", default=True)
    afk_pa_min_drop_percent = fields.Float("Minimum Price Drop (%)", config_parameter=P + "min_drop_percent", default=0.0)
    afk_pa_cooldown_hours = fields.Integer("Hours Between Two Alerts", config_parameter=P + "cooldown_hours", default=12)
    afk_pa_daily_limit = fields.Integer("Max Messages per Customer per Day", config_parameter=P + "daily_limit", default=10)
    afk_pa_max_alerts = fields.Integer("Max Followed Products per Customer", config_parameter=P + "max_alerts_per_subscriber", default=100)
    afk_pa_rate_limit = fields.Integer("Max Subscriptions per Visitor per Hour", config_parameter=P + "rate_limit_per_hour", default=20)
    afk_pa_retry_max = fields.Integer("Delivery Attempts", config_parameter=P + "retry_max", default=4)
    afk_pa_full_recheck_hours = fields.Integer("Full Re-check Every (hours)", config_parameter=P + "full_recheck_hours", default=6)
    afk_pa_batch_size = fields.Integer("Batch Size", config_parameter=P + "batch_size", default=200)
    afk_pa_attribution_days = fields.Integer("Order Attribution Window (days)", config_parameter=P + "attribution_days", default=14)
    afk_pa_history_days = fields.Integer("Price History Shown (days)", config_parameter=P + "history_days", default=180)

    afk_pa_check_interval = fields.Integer("Check Every", compute="_compute_afk_pa_cron", inverse="_inverse_afk_pa_cron")
    afk_pa_check_interval_type = fields.Selection(
        [("minutes", "Minutes"), ("hours", "Hours")], string="Check Unit",
        compute="_compute_afk_pa_cron", inverse="_inverse_afk_pa_cron")

    afk_pa_whatsapp_phone_number_id = fields.Char("Phone Number ID", config_parameter=P + "whatsapp_phone_number_id")
    afk_pa_whatsapp_token = fields.Char("Access Token", config_parameter=P + "whatsapp_token")
    afk_pa_whatsapp_api_version = fields.Char("Graph API Version", config_parameter=P + "whatsapp_api_version", default="v21.0")
    afk_pa_whatsapp_header_image = fields.Boolean("Templates Have an Image Header", config_parameter=P + "whatsapp_header_image")
    afk_pa_whatsapp_template_price_drop = fields.Char("Price Drop Template", config_parameter=P + "whatsapp_template_price_drop", default="afkary_price_drop")
    afk_pa_whatsapp_template_target_reached = fields.Char("Target Price Template", config_parameter=P + "whatsapp_template_target_reached", default="afkary_target_price")
    afk_pa_whatsapp_template_back_in_stock = fields.Char("Back-in-Stock Template", config_parameter=P + "whatsapp_template_back_in_stock", default="afkary_back_in_stock")

    def _afk_cron(self):
        return self.env.ref("afkary_product_alerts.ir_cron_check_alerts", raise_if_not_found=False)

    @api.depends("company_id")
    def _compute_afk_pa_cron(self):
        cron = self._afk_cron()
        for settings in self:
            settings.afk_pa_check_interval = cron.interval_number if cron else 15
            settings.afk_pa_check_interval_type = (
                cron.interval_type if cron and cron.interval_type in ("minutes", "hours") else "minutes")

    def _inverse_afk_pa_cron(self):
        cron = self._afk_cron()
        for settings in self:
            if cron and settings.afk_pa_check_interval > 0:
                cron.sudo().write({
                    "interval_number": settings.afk_pa_check_interval,
                    "interval_type": settings.afk_pa_check_interval_type or "minutes",
                })
