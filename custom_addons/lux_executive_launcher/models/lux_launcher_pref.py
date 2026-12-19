from odoo import api, fields, models


class LuxLauncherAppPref(models.Model):
    """Per-user launcher preferences for one application (root menu).

    Stores favourites and usage statistics (recent / frequent apps). A global
    record rule restricts every user to their own rows.
    """

    _name = 'lux.launcher.app.pref'
    _description = 'Executive Launcher App Preference'
    _order = 'last_visit desc, id desc'

    user_id = fields.Many2one(
        'res.users', required=True, index=True, ondelete='cascade',
        default=lambda self: self.env.uid,
    )
    menu_id = fields.Many2one('ir.ui.menu', string='Application', required=True, ondelete='cascade')
    is_favorite = fields.Boolean(default=False)
    favorite_sequence = fields.Integer(default=10)
    visit_count = fields.Integer(default=0)
    last_visit = fields.Datetime()

    _user_menu_unique = models.Constraint(
        'UNIQUE(user_id, menu_id)',
        'Each application can only have one preference row per user.',
    )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @api.model
    def _lux_check_app(self, menu_id):
        """Return the root menu if the current user can see it, else an empty recordset.

        Uses ``get_user_roots`` (the same visibility filter as the web client),
        so a user can never store preferences for an app they cannot open.
        """
        menu_id = int(menu_id or 0)
        if not menu_id:
            return self.env['ir.ui.menu']
        return self.env['ir.ui.menu'].get_user_roots().filtered(lambda m: m.id == menu_id)

    @api.model
    def _lux_get_or_create(self, menu):
        pref = self.search([('user_id', '=', self.env.uid), ('menu_id', '=', menu.id)], limit=1)
        if not pref:
            pref = self.create({'user_id': self.env.uid, 'menu_id': menu.id})
        return pref

    @api.model
    def lux_get_preferences(self, limit=8):
        prefs = self.search([('user_id', '=', self.env.uid)])
        favorites = prefs.filtered('is_favorite').sorted(lambda p: (p.favorite_sequence, p.id))
        visited = prefs.filtered('last_visit')
        recent = visited.sorted('last_visit', reverse=True)[:limit]
        frequent = visited.filtered(lambda p: p.visit_count > 1).sorted(
            lambda p: (-p.visit_count, -(p.last_visit.timestamp() if p.last_visit else 0)))[:limit]
        return {
            'favorites': favorites.menu_id.ids,
            'recent': recent.menu_id.ids,
            'frequent': [{'id': p.menu_id.id, 'count': p.visit_count} for p in frequent],
        }

    # ------------------------------------------------------------------
    # Public API (called from the launcher)
    # ------------------------------------------------------------------

    @api.model
    def lux_toggle_favorite(self, menu_id):
        menu = self._lux_check_app(menu_id)
        if menu:
            pref = self._lux_get_or_create(menu)
            pref.is_favorite = not pref.is_favorite
        return self.lux_get_preferences()

    @api.model
    def lux_track_visit(self, menu_id):
        menu = self._lux_check_app(menu_id)
        if menu:
            pref = self._lux_get_or_create(menu)
            pref.write({'visit_count': pref.visit_count + 1, 'last_visit': fields.Datetime.now()})
        return True

    @api.model
    def lux_clear_recent(self):
        prefs = self.search([('user_id', '=', self.env.uid)])
        prefs.write({'last_visit': False, 'visit_count': 0})
        prefs.filtered(lambda p: not p.is_favorite).unlink()
        return self.lux_get_preferences()
