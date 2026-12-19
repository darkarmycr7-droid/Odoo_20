from odoo import SUPERUSER_ID, api

from odoo.addons.afkary_website_carousel import _set_new_arrivals_carousel


def migrate(cr, version):
    _set_new_arrivals_carousel(api.Environment(cr, SUPERUSER_ID, {}), True)
