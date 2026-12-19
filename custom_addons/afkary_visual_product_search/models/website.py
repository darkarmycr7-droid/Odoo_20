from odoo import api, fields, models
from odoo.exceptions import ValidationError


class Website(models.Model):
    _inherit = "website"

    afk_vs_enabled = fields.Boolean(string="Visual Search", default=True)
    afk_vs_upload = fields.Boolean(string="Image Upload", default=True)
    afk_vs_camera = fields.Boolean(string="Camera Search", default=True)
    afk_vs_provider = fields.Selection(
        selection=lambda self: self.env["afkary.visual.provider"]._get_providers(),
        string="Visual Search AI Provider", default="local", required=True,
        help="The local model always compares the photo with the product images. A cloud provider can "
        "describe the photo better (brand, text, details), but receives the customer's photo.",
    )
    afk_vs_api_key = fields.Char(string="Visual Search API Key", groups="base.group_system", copy=False)
    afk_vs_ai_model = fields.Char(string="Visual Search AI Model")
    afk_vs_min_score = fields.Integer(
        string="Minimum Match Score", default=45,
        help="0 to 100. Products whose estimated match with the photo is lower are not shown.",
    )
    afk_vs_exact_similarity = fields.Integer(
        string="Exact Match Similarity", default=88,
        help="0 to 100. Visual similarity from which a product is presented as the same product as the photo.",
    )
    afk_vs_max_results = fields.Integer(string="Maximum Visual Search Results", default=48)
    afk_vs_max_upload_mb = fields.Integer(string="Maximum Photo Size (MB)", default=8)
    afk_vs_rate_limit = fields.Integer(
        string="Visual Searches per Visitor", default=30,
        help="Photo searches allowed per visitor in 10 minutes. Protects the server against abuse.",
    )

    @api.constrains(
        "afk_vs_min_score", "afk_vs_exact_similarity", "afk_vs_max_results", "afk_vs_max_upload_mb",
        "afk_vs_rate_limit")
    def _check_afk_vs_numbers(self):
        _ = self.env._
        for website in self:
            if not 0 <= website.afk_vs_min_score <= 100 or not 50 <= website.afk_vs_exact_similarity <= 100:
                raise ValidationError(_("The minimum match score must be between 0 and 100, the exact match similarity between 50 and 100."))
            if not 8 <= website.afk_vs_max_results <= 96:
                raise ValidationError(_("The maximum number of visual search results must be between 8 and 96."))
            if not 1 <= website.afk_vs_max_upload_mb <= 20:
                raise ValidationError(_("The maximum photo size must be between 1 and 20 MB."))
            if website.afk_vs_rate_limit < 1:
                raise ValidationError(_("Allow at least one visual search per visitor."))

    def write(self, vals):
        if {"afk_vs_provider", "afk_vs_api_key", "afk_vs_ai_model"} & vals.keys():
            for website in self:
                self.env["afkary.visual.provider"]._resume(website)
        return super().write(vals)

    def _afk_vs_options(self):
        """What the search bar offers on this website; empty when visual search is off."""
        self.ensure_one()
        website = self.sudo()
        if not (website.afk_vs_enabled and (website.afk_vs_upload or website.afk_vs_camera)):
            return {}
        if not self.has_ecommerce_access() or not self.env["afkary.visual.index"]._is_ready():
            return {}
        return {
            "upload": website.afk_vs_upload,
            "camera": website.afk_vs_camera,
            "max_mb": website.afk_vs_max_upload_mb,
            "cloud": self.env["afkary.visual.provider"]._is_available(website),
        }
