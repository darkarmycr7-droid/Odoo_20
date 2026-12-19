from odoo import _, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    afk_support_whatsapp = fields.Boolean(
        related="website_id.afk_support_whatsapp", readonly=False)
    afk_support_whatsapp_number = fields.Char(
        related="website_id.afk_support_whatsapp_number", readonly=False)
    afk_support_call = fields.Boolean(
        related="website_id.afk_support_call", readonly=False)
    afk_support_phone = fields.Char(
        related="website_id.afk_support_phone", readonly=False)
    afk_support_heading = fields.Char(
        related="website_id.afk_support_heading", readonly=False)
    afk_support_description = fields.Text(
        related="website_id.afk_support_description", readonly=False)
    afk_support_message = fields.Text(
        related="website_id.afk_support_message", readonly=False)
    afk_support_position = fields.Selection(
        related="website_id.afk_support_position", readonly=False)
    afk_support_visibility = fields.Selection(
        related="website_id.afk_support_visibility", readonly=False)
    afk_support_hours = fields.Boolean(
        related="website_id.afk_support_hours", readonly=False)
    afk_support_hour_from = fields.Float(
        related="website_id.afk_support_hour_from", readonly=False)
    afk_support_hour_to = fields.Float(
        related="website_id.afk_support_hour_to", readonly=False)
    afk_support_tz = fields.Selection(
        related="website_id.afk_support_tz", readonly=False)
    afk_support_mon = fields.Boolean(
        related="website_id.afk_support_mon", readonly=False)
    afk_support_tue = fields.Boolean(
        related="website_id.afk_support_tue", readonly=False)
    afk_support_wed = fields.Boolean(
        related="website_id.afk_support_wed", readonly=False)
    afk_support_thu = fields.Boolean(
        related="website_id.afk_support_thu", readonly=False)
    afk_support_fri = fields.Boolean(
        related="website_id.afk_support_fri", readonly=False)
    afk_support_sat = fields.Boolean(
        related="website_id.afk_support_sat", readonly=False)
    afk_support_sun = fields.Boolean(
        related="website_id.afk_support_sun", readonly=False)

    def action_afk_support_texts(self):
        """Open the popup texts on the website itself, where they can be translated."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Support Popup Texts"),
            "res_model": "website",
            "res_id": self.website_id.id,
            "views": [(self.env.ref("afkary_website_support.website_view_form_support_texts").id, "form")],
            "target": "new",
        }
