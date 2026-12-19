from contextvars import ContextVar

from odoo import fields, models, api, _
from odoo.http import request

# Odoo 20: ir.ui.menu._visible_menu_ids() is cached per *group set* and calls
# search_fetch(). Hidden menus are per *user*, so they must not be applied inside
# that shared cache (otherwise one user's hidden menus would be hidden for every
# user with the same groups). They are applied after it instead.
_SKIP_HIDDEN_MENUS = ContextVar('pc_am_skip_hidden_menus', default=False)


class ir_ui_menu(models.Model):
    _inherit = 'ir.ui.menu'

    def _pc_am_hidden_menu_ids(self):
        try:
            # Odoo 20: also works without HTTP request (RPC tests, shell, cron)
            cookie = request.httprequest.cookies.get('cids') if request else None
            cids = cookie and cookie.split('-')[0] or self.env.company.id
            cids = int(cids)
            if cids not in self.env.user.company_ids.ids:
                cids = self.env.company.id
            return set(self.env.user.sudo().access_management_ids.filtered(lambda line: line.is_apply_on_without_company == True or cids in line.company_ids.ids).mapped('hide_menu_ids.menu_id'))
        except Exception:
            return set()

    @api.model
    def search_fetch(self, domain, field_names=None, offset=0, limit=None, order=None):
        ids = super(ir_ui_menu, self).search_fetch(domain, field_names, offset=0, limit=None, order=order)
        if _SKIP_HIDDEN_MENUS.get():
            return ids
        hidden = self._pc_am_hidden_menu_ids()
        all_menu = [menu_id for menu_id in ids.ids if menu_id not in hidden]
        return self.browse(all_menu)

    @api.model
    def _visible_menu_ids(self, debug=False):
        token = _SKIP_HIDDEN_MENUS.set(True)
        try:
            visible = super()._visible_menu_ids(debug)
        finally:
            _SKIP_HIDDEN_MENUS.reset(token)
        hidden = self._pc_am_hidden_menu_ids()
        return visible - hidden if hidden else visible

    @api.model_create_multi
    def create(self, vals_list):
        res = super(ir_ui_menu, self).create(vals_list)
        menu_item_obj = self.env['menu.item'].sudo()
        for record in res:
            menu_item_obj.create({'name':record.display_name,'menu_id':record.id})
        return res

    def unlink(self):
        menu_item_obj = self.env['menu.item'].sudo()
        for record in self:
            menu_item_obj.search([('menu_id','=',record.id)]).unlink()
        return super(ir_ui_menu, self).unlink()

