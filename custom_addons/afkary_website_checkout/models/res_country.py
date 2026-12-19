from odoo import models


class ResCountry(models.Model):
    _inherit = "res.country"

    def _enforce_city_choice(self):
        """Let Kuwait use the Area (res.city) dropdown on the address form.

        Odoo 20 enables the city dropdown on the frontend for a fixed list of
        countries only (BR, CL, PE, CO, TW). Kuwait follows the same rule:
        "Enforce Cities" ticked on the country and at least one area defined.
        """
        if self and len(self) == 1 and self.code == "KW":
            return self.enforce_cities and bool(
                self.env["res.city"].search_count([("country_id", "=", self.id)], limit=1)
            )
        return super()._enforce_city_choice()
