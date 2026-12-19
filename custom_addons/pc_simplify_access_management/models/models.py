from odoo import api, fields, models, tools, _
from odoo.exceptions import UserError, AccessError
# from odoo.osv import expression
from odoo.tools.safe_eval import safe_eval
from odoo.tools.sql import SQL
from .query_prepare import search_data
from odoo.fields import Domain



class BaseModel(models.AbstractModel):
    _inherit = 'base'

    @api.model
    def get_views(self, views, options=None):
        res = super().get_views(views, options)
        form_toolbar = res['views'].get('form', {}).get('toolbar') or False
        tree_toolbar = res['views'].get('list', {}).get('toolbar') or False
        # remove_action = self.env['remove.action'].sudo().search(
        #     [('access_management_id.active', '=', True),
        #      ('access_management_id', 'in', self.env.user.access_management_ids.ids),
        #      ('model_id.model', '=', self._name)])
        
        # remove_action -= remove_action.filtered(lambda x: x.access_management_id.is_apply_on_without_company == False and self.env.company.id not in x.access_management_id.company_ids.ids)
        remove_action = search_data(self, 'remove.action', search_model=self._name)
        if remove_action:
            if form_toolbar or tree_toolbar:
                remove_server_action = remove_action.mapped('server_action_ids.action_id').ids
                remove_print_action = remove_action.mapped('report_action_ids.action_id').ids
            if form_toolbar:
                if res['views']['form']['toolbar'].get('action', False):
                    action = [rec for rec in res['views']['form']['toolbar']['action'] if
                            rec.get('id', False) not in remove_server_action]
                    res['views']['form']['toolbar']['action'] = action
                if res['views']['form']['toolbar'].get('print', False):
                    prints = [rec for rec in res['views']['form']['toolbar']['print'] if
                            rec.get('id', False) not in remove_print_action]
                    res['views']['form']['toolbar']['print'] = prints
            if tree_toolbar:
                if res['views']['list']['toolbar'].get('action', False):
                    action = [rec for rec in res['views']['list']['toolbar']['action'] if
                            rec.get('id', False) not in remove_server_action]
                    res['views']['list']['toolbar']['action'] = action
                if res['views']['list']['toolbar'].get('print', False):
                    prints = [rec for rec in res['views']['list']['toolbar']['print'] if
                            rec.get('id', False) not in remove_print_action]
                    res['views']['list']['toolbar']['print'] = prints

            # for view_data in set(remove_action.mapped('view_data_ids.techname')):
            #     if res['views'].get(view_data):
            #         res['views'].pop(view_data)
            #     for view_data_list in views:
            #         if view_data in view_data_list:
            #             views.pop(views.index(view_data_list))
                # for view_data_list in views:
                #     if view_data == view_data_list[1]:
                #         views.pop(views.index(view_data_list))
      
        return res

    # Odoo 20: BaseModel.load_views() no longer exists (the web client only calls
    # get_views()). Hidden view types are removed from the action itself in
    # controllers/action.py, which still covers this feature.

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type='form', **options):
        # Odoo 20 caches post-processed views without the user in the key, but the
        # views below are adapted per user (hidden fields, buttons, chatter,
        # create/edit/delete...). Add the user and company so that one user's
        # restrictions are never served to another user.
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self.env.uid, self.env.company.id)

    @api.model
    def _get_view(self, view_id=None, view_type='form', **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        readonly_access_id = search_data(self, 'access.management', condition=('readonly', '=', True), operator='AND')
        access_recs = search_data(self, 'access.domain.ah', search_model=self._name)
        access_model_recs = search_data(self, 'remove.action', search_model=self._name)

        if view_type == 'form':
            access_management_id = search_data(self, 'access.management', condition=('hide_chatter', '=', True),operator='AND', limit=1)
            if access_management_id:
                for chatter_path in arch.xpath("//chatter"):
                    chatter_path.getparent().remove(chatter_path)
            else:
                hide_chatter_id = search_data(self, 'hide.chatter', search_model=self._name, condition=('hide_chatter', '=', True), operator='AND', limit=1)
                if hide_chatter_id:
                    for chatter_path in arch.xpath("//chatter"):
                        chatter_path.getparent().remove(chatter_path)

        if view_type in ['kanban', 'list']:
            restrict_import = search_data(self, 'access.management', condition=('hide_import', '=', True), operator='AND', limit=1)
            if restrict_import or (access_model_recs and access_model_recs.filtered(lambda x: x.restrict_import)):
                doc = arch
                doc.attrib.update({'import': 'false'})
                arch = doc

            restrict_export = search_data(self, 'access.management', condition=('hide_export', '=', True), operator='AND', limit=1)

            if access_model_recs and (access_model_recs.filtered(lambda x: x.restrict_export) or restrict_export):
                doc = arch
                doc.attrib.update({'export_xlsx': 'false'})
                arch = doc

        if readonly_access_id:
            if view_type in ['form', 'list', 'kanban', 'gantt','pivot','graph']:
                arch.attrib.update({'create': 'false', 'delete': 'false', 'edit': 'false'})
        # if readonly_access_id:
        #     if view_type == 'form':
        #         arch.attrib.update({'create': 'false', 'delete': 'false', 'edit': 'false'})

        #     if view_type == 'list':
        #         arch.attrib.update({'create': 'false', 'delete': 'false', 'edit': 'false'})

        #     if view_type == 'kanban':
        #         arch.attrib.update({'create': 'false', 'delete': 'false', 'edit': 'false'})

        else:

            if access_model_recs:
                delete = 'true'
                edit = 'true'
                create = 'true'
                for access_model in access_model_recs:
                    if access_model.restrict_create:
                        create = 'false'
                    if access_model.restrict_edit:
                        edit = 'false'
                    if access_model.restrict_delete:
                        delete = 'false'

                if view_type in ['form', 'list', 'kanban', 'gantt','pivot','graph']:
                    arch.attrib.update({'create': create, 'delete': delete, 'edit': edit})

                elif view_type == 'calendar':
                    if 'js_class' in arch.attrib:
                        arch.attrib.update({'js_class':''})
                    arch.attrib.update({'create': create, 'delete': delete, 'edit': edit})

            if access_recs:
                delete = 'false'
                edit = 'false'
                create = 'false'
                for access_rec in access_recs:
                    if access_rec.create_right:
                        create = 'true'
                    if access_rec.write_right:
                        edit = 'true'
                    if access_rec.delete_right:
                        delete = 'true'

                if view_type in ['form', 'list', 'kanban', 'gantt','pivot','graph']:
                    arch.attrib.update({'create': create, 'delete': delete, 'edit': edit})

                elif view_type == 'calendar':
                    if 'js_class' in arch.attrib:
                        arch.attrib.update({'js_class':''})
                    arch.attrib.update({'create': create, 'delete': delete, 'edit': edit})

        return arch, view

    # Odoo 20: the create/write/unlink checks of the Domain Access rules that were
    # defined here (_get_access_management_domain_record,
    # _check_access_management_right, _display_access_management_error and the
    # create/write/unlink overrides) moved to access_enforcement.py, where they are
    # enforced through Odoo 20's central access check (_access_domain).
