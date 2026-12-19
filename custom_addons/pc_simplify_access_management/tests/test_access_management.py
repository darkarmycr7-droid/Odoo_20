# -*- coding: utf-8 -*-
"""Odoo 20 migration tests for Simplify Access Management.

They check that the restrictions are enforced by the server (ORM and RPC),
never grant more than standard Odoo access, and are refreshed when rules change.
"""
from lxml import etree

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged
from odoo.tests.common import JsonRpcException
from odoo.tools import mute_logger

GROUPS = 'base.group_user,base.group_partner_manager'


class AccessManagementCommon:

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.company = env.company
        cls.company2 = env['res.company'].create({'name': 'AM Second Company'})
        cls.user = new_test_user(env, 'am_employee', groups=GROUPS, password='am_employee_pwd_123',
                                 company_ids=[(6, 0, [cls.company.id, cls.company2.id])])
        cls.other = new_test_user(env, 'am_colleague', groups=GROUPS, password='am_colleague_pwd_123')
        cls.admin = env.ref('base.user_admin')
        Partner = env['res.partner']
        cls.alpha = Partner.create({'name': 'Alpha Customer'})
        cls.beta = Partner.create({'name': 'Beta Customer'})
        cls.m_partner = env['ir.model']._get('res.partner')

    def _rule(self, **vals):
        vals.setdefault('name', 'Test rule')
        vals.setdefault('user_ids', [(6, 0, [self.user.id])])
        return self.env['access.management'].create(vals)

    def _domain_line(self, model, domain='[]', **rights):
        vals = {'model_id': self.env['ir.model']._get(model).id,
                'apply_domain': domain != '[]', 'domain': domain}
        vals.update(rights)
        return (0, 0, vals)


@tagged('post_install', '-at_install', 'pc_simplify_access_management')
class TestAccessManagement(AccessManagementCommon, TransactionCase):

    # ------------------------------------------------------------ read-only
    def test_readonly_user(self):
        partner = self.alpha.with_user(self.user)
        partner.write({'comment': 'before'})  # allowed without rule
        self._rule(readonly=True)
        self.assertTrue(partner.read(['name']))
        self.assertIn(self.alpha, self.env['res.partner'].with_user(self.user).search([]))
        with self.assertRaisesRegex(AccessError, 'Due to access management rule'):
            partner.write({'comment': 'after'})
        with self.assertRaisesRegex(AccessError, 'Due to access management rule'):
            self.env['res.partner'].with_user(self.user).create({'name': 'New'})
        with self.assertRaises(AccessError):
            partner.unlink()
        self.assertFalse(self.env['res.partner'].with_user(self.user).has_access('write'))
        # other users and sudo are not affected
        self.alpha.with_user(self.other).write({'comment': 'colleague'})
        partner.sudo().write({'comment': 'sudo'})

    def test_readonly_user_can_still_use_own_preferences(self):
        self._rule(readonly=True)
        # bookkeeping done by Odoo itself for the user must keep working
        self.user.with_user(self.user).sudo(False)._update_last_login()

    def test_admin_cannot_be_readonly(self):
        with self.assertRaises(UserError):
            self._rule(readonly=True, user_ids=[(6, 0, [self.admin.id])])
        rule = self._rule(readonly=False, user_ids=[(6, 0, [self.admin.id])])
        with self.assertRaises(UserError):
            rule.write({'readonly': True})

    def test_rule_toggle_refreshes_cache(self):
        partner = self.alpha.with_user(self.user)
        rule = self._rule(readonly=True)
        with self.assertRaises(AccessError):
            partner.write({'comment': 'x'})
        rule.active = False
        partner.write({'comment': 'x'})
        rule.active = True
        with self.assertRaises(AccessError):
            partner.write({'comment': 'y'})
        rule.user_ids = [(5, 0, 0)]
        partner.write({'comment': 'y'})
        self.user.access_management_ids = [(4, rule.id)]
        with self.assertRaises(AccessError):
            partner.write({'comment': 'z'})

    # ------------------------------------------------------------ domain access
    def test_domain_access_record_filter(self):
        self._rule(access_domain_ah_ids=[self._domain_line(
            'res.partner', "[('name', 'ilike', 'Alpha')]",
            read_right=True, write_right=True, create_right=False, delete_right=False)])
        Partner = self.env['res.partner'].with_user(self.user)
        found = Partner.search([('name', 'like', 'Customer')])
        self.assertEqual(found, self.alpha, "record filter must apply to searches")
        # read of a record outside the filter is refused
        with self.assertRaises(AccessError):
            self.beta.with_user(self.user).read(['name'])
        # write inside the filter is allowed, outside refused
        self.alpha.with_user(self.user).write({'comment': 'ok'})
        with self.assertRaisesRegex(AccessError, 'Due to access management rule'):
            self.beta.with_user(self.user).write({'comment': 'no'})
        # no create / delete right
        with self.assertRaisesRegex(AccessError, 'Due to access management rule'):
            Partner.create({'name': 'Alpha 2'})
        with self.assertRaises(AccessError):
            self.alpha.with_user(self.user).unlink()
        # partners of users stay visible (as on Odoo 19)
        self.assertIn(self.other.partner_id, Partner.search([]))
        # the colleague is not restricted
        self.assertIn(self.beta, self.env['res.partner'].with_user(self.other).search([]))

    def test_domain_access_without_read(self):
        self._rule(access_domain_ah_ids=[self._domain_line(
            'res.partner.category', read_right=False, apply_domain=True, domain='[["id","=",False]]')])
        self.env['res.partner.category'].create({'name': 'Tag'})
        self.assertFalse(self.env['res.partner.category'].with_user(self.user).search([]))

    def test_domain_access_placeholders_and_date_filter(self):
        # 0 = current user, date_filter = virtual operator of the Odoo 19 widget
        self.alpha.user_id = self.user
        self.beta.user_id = self.other
        self._rule(access_domain_ah_ids=[self._domain_line(
            'res.partner', "[('user_id', 'in', [0]), ('create_date', 'date_filter', 'today')]",
            read_right=True)])
        found = self.env['res.partner'].with_user(self.user).search([('name', 'like', 'Customer')])
        self.assertEqual(found, self.alpha)

    def test_cannot_grant_more_than_odoo(self):
        """A rule with every right never gives access Odoo itself refuses."""
        self._rule(access_domain_ah_ids=[self._domain_line(
            'res.groups', read_right=True, create_right=True, write_right=True, delete_right=True)])
        with self.assertRaises(AccessError):
            self.env['res.groups'].with_user(self.user).create({'name': 'Escalation'})
        with self.assertRaises(AccessError):
            self.env.ref('base.group_system').with_user(self.user).write({'name': 'x'})
        with self.assertRaises(AccessError):
            self.env['res.users'].with_user(self.user).browse(self.admin.id).write({'login': 'hacked'})

    @mute_logger('odoo.addons.pc_simplify_access_management.models.access_enforcement')
    def test_invalid_filter_fails_closed(self):
        self._rule(access_domain_ah_ids=[self._domain_line(
            'res.partner', "[('name', 'ilike', undefined_name)]", read_right=True)])
        found = self.env['res.partner'].with_user(self.user).search([('name', 'like', 'Customer')])
        self.assertFalse(found)

    # ------------------------------------------------------------ multi-company
    def test_company_specific_rule(self):
        self._rule(readonly=True, is_apply_on_without_company=False,
                   company_ids=[(6, 0, [self.company2.id])])
        partner = self.alpha.with_user(self.user)
        # main company: rule does not apply
        partner.with_company(self.company).write({'comment': 'main'})
        # second company: rule applies
        with self.assertRaises(AccessError):
            partner.with_company(self.company2).write({'comment': 'second'})

    def test_spoofed_company_is_ignored(self):
        """Switching to (or faking) another company does not escape a rule."""
        self._rule(readonly=True)  # "Apply Without Company": all companies
        for cids in ([self.company2.id], [self.company2.id, self.company.id]):
            with self.assertRaises(AccessError):
                self.alpha.with_user(self.user).with_context(allowed_company_ids=cids).write({'comment': 'x'})
        # a company the user does not belong to is refused by Odoo itself
        with self.assertRaises(AccessError):
            self.alpha.with_user(self.other).with_context(
                allowed_company_ids=[self.company2.id]).write({'comment': 'x'})

    # ------------------------------------------------------------ menus
    def _root_menu_ids(self, user):
        menus = self.env['ir.ui.menu'].with_user(user).load_menus(False)
        return set(menus['root']['children'])

    def test_hide_menu_is_per_user(self):
        roots = self._root_menu_ids(self.user)
        self.assertTrue(roots)
        menu_id = sorted(roots)[0]
        item = self.env['menu.item'].search([('menu_id', '=', menu_id)], limit=1)
        self.assertTrue(item, "post_init_hook must have created menu.item records")
        self._rule(hide_menu_ids=[(6, 0, item.ids)])
        self.assertNotIn(menu_id, self._root_menu_ids(self.user))
        # same groups, no rule: the menu must stay visible (no cache leak)
        self.assertIn(menu_id, self._root_menu_ids(self.other))
        self.assertNotIn(menu_id, self.env['ir.ui.menu'].with_user(self.user).get_user_roots().ids)
        self.assertIn(menu_id, self.env['ir.ui.menu'].with_user(self.other).get_user_roots().ids)

    # ------------------------------------------------------------ views
    def _arch(self, user, view_type, model='res.partner'):
        res = self.env[model].with_user(user).get_views([(False, view_type)])
        return etree.fromstring(res['views'][view_type]['arch'])

    def test_field_restrictions_and_view_cache(self):
        field = self.env['ir.model.fields']._get('res.partner', 'phone')
        self._rule(hide_field_ids=[(0, 0, {'model_id': self.m_partner.id,
                                           'field_id': [(6, 0, field.ids)], 'invisible': True})])
        arch = self._arch(self.user, 'form')
        nodes = arch.xpath("//field[@name='phone']")
        self.assertTrue(nodes and all(n.get('invisible') in ('1', 'True') for n in nodes))
        # colleague gets his own (unrestricted) view, not the cached one
        other_nodes = self._arch(self.other, 'form').xpath("//field[@name='phone']")
        self.assertTrue(other_nodes and not any(n.get('invisible') == '1' for n in other_nodes))
        self.assertIn('phone', self.env['access.management'].with_user(self.user).get_hidden_field('res.partner'))

    def test_import_export_and_buttons(self):
        self._rule(hide_import=True, hide_export=True, remove_action_ids=[(0, 0, {
            'model_id': self.m_partner.id, 'restrict_export': True, 'restrict_create': True,
            'restrict_delete': True})])
        arch = self._arch(self.user, 'list')
        self.assertEqual(arch.get('import'), 'false')
        self.assertEqual(arch.get('export_xlsx'), 'false')
        self.assertEqual(arch.get('create'), 'false')
        self.assertEqual(arch.get('delete'), 'false')
        self.assertIn('export', self.env['access.management'].with_user(self.user).get_remove_options('res.partner'))
        self.assertNotEqual(self._arch(self.other, 'list').get('import'), 'false')

    def test_readonly_views(self):
        self._rule(readonly=True)
        arch = self._arch(self.user, 'form')
        self.assertEqual((arch.get('create'), arch.get('edit'), arch.get('delete')), ('false', 'false', 'false'))

    def test_chatter_hidden(self):
        self._rule(hide_chatter=True)
        self.assertFalse(self._arch(self.user, 'form').xpath('//chatter'))
        self.assertTrue(self._arch(self.other, 'form').xpath('//chatter'))

    def test_search_view_loads_with_hidden_filters(self):
        # _postprocess_tag_filter used to call a non-existent super method
        for user in (self.user, self.admin):
            self.assertTrue(self._arch(user, 'search').xpath('//filter'))


@tagged('post_install', '-at_install', 'pc_simplify_access_management')
class TestAccessManagementRpc(AccessManagementCommon, HttpCase):

    def _call(self, model, method, args, kwargs=None):
        return self.make_jsonrpc_request('/web/dataset/call_kw', {
            'model': model, 'method': method, 'args': args, 'kwargs': kwargs or {}})

    def test_rpc_cannot_bypass(self):
        self._rule(readonly=True, access_domain_ah_ids=[self._domain_line(
            'res.partner', "[('name', 'ilike', 'Alpha')]", read_right=True, write_right=True)])
        self.authenticate('am_employee', 'am_employee_pwd_123')
        ids = self._call('res.partner', 'search', [[('name', 'like', 'Customer')]])
        self.assertEqual(ids, [self.alpha.id])
        for method, args in (('write', [[self.alpha.id], {'comment': 'rpc'}]),
                             ('create', [{'name': 'RPC'}]),
                             ('unlink', [[self.alpha.id]]),
                             ('read', [[self.beta.id], ['name']])):
            with self.subTest(method=method), self.assertRaises(JsonRpcException):
                self._call('res.partner', method, args)
        # the rule model itself cannot be changed by the restricted user
        rule = self.env['access.management'].search([('user_ids', 'in', self.user.id)], limit=1)
        with self.assertRaises(JsonRpcException):
            self._call('access.management', 'write', [rule.ids, {'active': False}])

    def test_disable_login(self):
        self._rule(disable_login=True)
        with self.assertRaises(Exception):
            self.authenticate('am_employee', 'am_employee_pwd_123')
        self.authenticate('am_colleague', 'am_colleague_pwd_123')

    def test_readonly_user_can_open_web_client(self):
        self._rule(readonly=True)
        self.authenticate('am_employee', 'am_employee_pwd_123')
        response = self.url_open('/odoo')
        self.assertEqual(response.status_code, 200)
        self.assertIn('odoo.__session_info__', response.text)

    def test_hidden_view_types_and_export_fields(self):
        action = self.env.ref('base.action_partner_form')
        kanban = self.env['view.data'].search([('techname', '=', 'kanban')], limit=1)
        field = self.env['ir.model.fields']._get('res.partner', 'phone')
        self._rule(remove_action_ids=[(0, 0, {'model_id': self.m_partner.id, 'view_data_ids': [(6, 0, kanban.ids)]})],
                   hide_field_ids=[(0, 0, {'model_id': self.m_partner.id, 'field_id': [(6, 0, field.ids)], 'invisible': True})])
        self.authenticate('am_employee', 'am_employee_pwd_123')
        result = self.make_jsonrpc_request('/web/action/load', {'action_id': action.id})
        self.assertNotIn('kanban', [view_type for _id, view_type in result['views']])
        fields_list = self.make_jsonrpc_request('/web/export/get_fields', {'model': 'res.partner', 'domain': []})
        self.assertNotIn('phone', [f['id'] for f in fields_list])
