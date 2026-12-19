from odoo import models


class Website(models.Model):
    _inherit = "website"

    def _afk_pa_config(self):
        """Product alert settings for website templates (ir.config_parameter is cached)."""
        return self.env["afkary.product.alert"].sudo()._afk_settings()

    def _afk_pa_unread_count(self):
        user = self.env.user
        if user._is_public():
            return 0
        return self.env["afkary.product.alert.notification"]._unread_count(user.partner_id)
