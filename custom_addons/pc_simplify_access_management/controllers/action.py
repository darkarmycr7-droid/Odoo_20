from odoo.addons.web.controllers.utils import ensure_db
from odoo.addons.web.controllers.action import Action
from odoo.addons.web.controllers.home import Home
from odoo.tools.translate import _
from odoo.http import request
from odoo.exceptions import UserError
from odoo import http
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode

class Action(Action):
    
    @http.route('/web/action/run', type='jsonrpc', auth="user")
    def run(self, action_id, context=None):
        res = super(Action,self).run(action_id, context)
        actions_and_prints = []
        if res:
            remove_action = request.env['remove.action'].sudo().search([('access_management_id.active', '=', True),
                                                                        ('access_management_id','in',request.env.user.access_management_ids.ids),
                                                                        ('model_id.model','=',res.get('res_model'))])
            
            remove_action -= remove_action.filtered(lambda x: x.access_management_id.is_apply_on_without_company == False and request.env.company.id not in x.access_management_id.company_ids.ids)

            for access in remove_action:
                actions_and_prints = actions_and_prints + access.mapped('report_action_ids.action_id').ids
                actions_and_prints = actions_and_prints + access.mapped('server_action_ids.action_id').ids
                for view_data in access.view_data_ids:
                    for b_view in res['views']:
                        if b_view[1] == view_data.techname:
                            res['views'].pop(res['views'].index(b_view))
        return res
    
    @http.route('/web/action/load', type='jsonrpc', auth="user")
    def load(self, action_id, context=None):
        # Odoo 20: the parameter is named 'context' (was 'additional_context')
        res = super(Action,self).load(action_id, context=context)
        if res:
            cids = int(request.httprequest.cookies.get('cids') and request.httprequest.cookies.get('cids').split('-')[0] or request.env.company.id)
            remove_action = request.env['remove.action'].sudo().search([('view_data_ids','!=',False),
                                                                    ('access_management_id.active', '=', True),
                                                                    ('access_management_id','in',request.env.user.access_management_ids.ids),
                                                                    ('model_id.model','=',res.get('res_model'))])
            
            remove_action -= remove_action.filtered(lambda x: x.access_management_id.is_apply_on_without_company == False and cids not in x.access_management_id.company_ids.ids)
            for view_data in set(remove_action.mapped('view_data_ids.techname')):
                for views_data_list in res.get('views'):
                    if view_data == views_data_list[1]:
                        res['views'].pop(res['views'].index(views_data_list))       
            if 'views' in res.keys() and not len(res.get('views')):
                raise UserError(_("You don't have the permission to access any views. Please contact to administrator."))
        return res
    

class Home(Home):

    # @http.route('/web', type='http', auth="none")
    @http.route()
    def web_client(self, s_action=None, **kw):
        ensure_db()
        # request.env['ir.ui.view'].flush_recordset()
        # request.env.flush_all()
        # request.env['ir.qweb'].clear_caches()
        # request.env['ir.ui.view'].clear_caches()
        # request.env.registry.clear_cache()
        # Odoo 20: registry.clear_all_caches() no longer exists. It is not needed
        # any more: per-user views are cached per user (see models.py,
        # _get_view_cache_key) and caches are cleared when rules change.
        
        user = request.env.user.browse(request.session.uid)
        cids = request.httprequest.cookies.get('cids', '').split('-')[0] or request.env.company.id
        cids = int(cids)
        
        access_management = request.env['access.management'].sudo().search([
            ('active', '=', True),
            ('disable_debug_mode', '=', True),
            ('user_ids', 'in', user.id)
        ], limit=1)

        if access_management:
            should_redirect = access_management.is_apply_on_without_company or cids in access_management.company_ids.ids
            if should_redirect and (kw.get('debug') != '0'):
                # Parse the URL and force debug=0, preserving other parameters
                parts = urlparse(request.httprequest.url)
                query = parse_qs(parts.query)
                query['debug'] = ['0']
                new_query = urlencode(query, doseq=True)
                new_parts = parts._replace(query=new_query)
                new_url = urlunparse(new_parts)
                return request.redirect(new_url)

        return super().web_client(s_action=s_action, **kw)
