from odoo import SUPERUSER_ID, api

from odoo.addons.afkary_website_carousel import ROOM_ROW, _set_cards_carousel


def migrate(cr, version):
    _set_cards_carousel(api.Environment(cr, SUPERUSER_ID, {}), ROOM_ROW, True)
