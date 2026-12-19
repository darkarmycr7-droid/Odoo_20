from odoo import api, fields, models
from odoo.exceptions import UserError

from ..tools import clip
from .visual_provider import ProviderError

PARAM = "afkary_visual_search."


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    afk_vs_enabled = fields.Boolean(related="website_id.afk_vs_enabled", readonly=False)
    afk_vs_upload = fields.Boolean(related="website_id.afk_vs_upload", readonly=False)
    afk_vs_camera = fields.Boolean(related="website_id.afk_vs_camera", readonly=False)
    afk_vs_provider = fields.Selection(related="website_id.afk_vs_provider", readonly=False)
    afk_vs_api_key = fields.Char(related="website_id.afk_vs_api_key", readonly=False)
    afk_vs_ai_model = fields.Char(related="website_id.afk_vs_ai_model", readonly=False)
    afk_vs_min_score = fields.Integer(related="website_id.afk_vs_min_score", readonly=False)
    afk_vs_exact_similarity = fields.Integer(related="website_id.afk_vs_exact_similarity", readonly=False)
    afk_vs_max_results = fields.Integer(related="website_id.afk_vs_max_results", readonly=False)
    afk_vs_max_upload_mb = fields.Integer(related="website_id.afk_vs_max_upload_mb", readonly=False)
    afk_vs_rate_limit = fields.Integer(related="website_id.afk_vs_rate_limit", readonly=False)

    # Shared by all websites: there is one image index.
    afk_vs_model = fields.Selection(
        selection=[(code, values[0]) for code, values in clip.MODELS.items()],
        string="Image Embedding Model", default=clip.DEFAULT_MODEL, config_parameter=PARAM + "model",
    )
    afk_vs_model_folder = fields.Char(
        string="Model Folder", config_parameter=PARAM + "model_folder",
        help="Folder holding one sub-folder per model. Empty: ~/odoo20/ai_models of the user running Odoo.",
    )
    afk_vs_batch_size = fields.Integer(
        string="Indexing Batch Size", default=16, config_parameter=PARAM + "batch_size",
        help="Images read by the model at once in the background job, then saved.",
    )
    afk_vs_index_status = fields.Html(compute="_compute_afk_vs_index_status", sanitize=False)

    @api.depends("afk_vs_model")
    def _compute_afk_vs_index_status(self):
        status = self.env["afkary.visual.index"]._status()
        html = self.env["ir.qweb"]._render("afkary_visual_product_search.index_status", {"status": status})
        for settings in self:
            settings.afk_vs_index_status = html

    def set_values(self):
        old = self.env["afkary.visual.index"]._model_code()
        super().set_values()
        for settings in self:
            if settings.afk_vs_batch_size and not 1 <= settings.afk_vs_batch_size <= 128:
                raise UserError(self.env._("The indexing batch size must be between 1 and 128."))
        if self.env["afkary.visual.index"]._model_code() != old:
            self.env["afkary.visual.index"].sudo()._action_rebuild()

    def action_afk_vs_rebuild(self):
        self.env["afkary.visual.index"]._action_rebuild()
        return self._afk_vs_notify(self.env._(
            "The image index is being rebuilt in the background. Customers keep using the current one meanwhile."))

    def action_afk_vs_sync(self):
        self.env["afkary.visual.index"]._action_sync()
        return self._afk_vs_notify(self.env._("New and changed product images will be indexed in a moment."))

    def action_afk_vs_test(self):
        """One small, paid request to check the saved key and model."""
        self.ensure_one()
        website = self.website_id
        if not website.sudo().afk_vs_api_key:
            raise UserError(self.env._("Enter the API key and save the settings first."))
        try:
            self.env["afkary.visual.provider"]._test(website)
        except ProviderError as error:
            raise UserError(self.env._("The AI provider did not answer: %s", error)) from error
        self.env["afkary.visual.provider"]._resume(website)
        return self._afk_vs_notify(self.env._("The AI provider answered correctly."), "success")

    def _afk_vs_notify(self, message, type_="info"):
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"type": type_, "message": message},
        }
