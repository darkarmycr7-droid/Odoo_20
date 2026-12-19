from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

from ..services.context import ReportContext
from ..services.registry import REPORTS
from .common import available_keys, requires


@tagged('post_install', '-at_install')
class TestPartnerAndHRReports(TransactionCase):
    """ Customer, supplier and HR reports reconcile with Odoo's records and with the other reports. """

    def setUp(self):
        super().setUp()
        self.admin = self.env.ref('base.user_admin')
        self.engine = self.env['afkary.report.engine'].with_user(self.admin)
        self.filters = {'period': 'this_year'}
        self.ctx = ReportContext(self.engine.env, self.filters)
        self.today = fields.Date.context_today(self.admin)

    def report(self, key, filters=None):
        return self.engine.run_report(key, self.filters if filters is None else filters, 0, 500)

    def kpi(self, result, key):
        return next(k for k in result['kpis'] if k['key'] == key)['value']

    def sale_total(self, domain):
        [(value,)] = self.ctx.env['sale.report']._read_group(
            [('state', 'not in', ('draft', 'sent', 'cancel'))] + self.ctx.company_domain() + domain, [], ['price_subtotal:sum'])
        return value or 0.0

    def sell(self, partner, days_ago=0):
        product = self.env['product.product'].create({'name': 'Afk report product', 'type': 'consu', 'list_price': 100.0})
        order = self.env['sale.order'].create({
            'partner_id': partner.id, 'order_line': [Command.create({'product_id': product.id, 'product_uom_qty': 2})]})
        order.action_confirm()
        order.date_order = fields.Datetime.now() - timedelta(days=days_ago)
        return order

    # ------------------------------------------------------------------
    def test_all_reports_run_with_every_option(self):
        multi = self.env['afkary.report.engine'].with_user(self.admin).with_context(
            allowed_company_ids=self.admin.company_ids.ids)
        for key in available_keys(self.env, 'customer_', 'supplier_', 'hr_'):
            for engine in (self.engine, multi):
                meta = engine.get_report_meta(key)
                variants = [{'period': p} for p in ('this_month', 'this_year', 'last_year')]
                for spec in meta['filters']:
                    if spec['type'] == 'selection':
                        variants += [{'period': 'this_year', spec['field']: option[0]} for option in spec['options']]
                for filters in variants:
                    result = engine.run_report(key, filters)
                    self.assertFalse([n for n in result['notes'] if 'access rights do not allow' in n], key)
                    for col in result['columns']:
                        if col.get('sortable'):
                            for direction in ('asc', 'desc'):
                                engine.run_report(key, filters, 0, 5, f"{col['sortable']} {direction}")

    # -- customers -----------------------------------------------------
    @requires('sale.report', 'account.move.line')
    def test_customer_reports_agree_with_sales(self):
        known = [('partner_id', '!=', False)] + self.ctx.date_domain('date')
        expected = self.sale_total(known)
        self.assertAlmostEqual(self.report('customer_top_customers_by_sales')['totals']['untaxed'], expected, places=2)
        self.assertAlmostEqual(self.report('customer_customer_purchase_history')['totals']['untaxed'], expected, places=2)
        self.assertAlmostEqual(self.report('customer_customer_purchase_frequency')['totals']['untaxed'], expected, places=2)
        self.assertAlmostEqual(self.report('customer_customer_segmentation')['totals']['untaxed'], expected, places=2)
        self.assertAlmostEqual(self.kpi(self.report('customer_complete_customer_list'), 'amount'), expected, places=2)
        comparison = self.report('customer_customer_sales_comparison')
        self.assertAlmostEqual(comparison['totals']['current'], self.sale_total(self.ctx.date_domain('date')), places=2)
        ledger = self.report('accounting_accounts_receivable', {'period': 'this_month'})
        balances = self.report('customer_customer_outstanding_balances', {'period': 'this_month'})
        self.assertEqual(balances['totals'], ledger['totals'])

    @requires('sale.report', 'product.product')
    def test_new_and_lapsed_customers(self):
        fresh = self.env['res.partner'].create({'name': 'Afk New Customer'})
        lapsed = self.env['res.partner'].create({'name': 'Afk Lapsed Customer'})
        self.sell(fresh)
        self.sell(lapsed, days_ago=45)
        new = self.report('customer_new_customer_report', {'period': 'this_month'})
        new_ids = {r['id'] for r in new['rows']}
        self.assertIn(fresh.id, new_ids)
        self.assertEqual(next(r for r in new['rows'] if r['id'] == fresh.id)['untaxed'], 200.0)
        if lapsed.id in new_ids:
            self.fail("a customer whose first order is 45 days old is not new this month")
        without_30 = {r['id'] for r in self.report('customer_customers_without_purchases_in_30_days', {})['rows']}
        without_60 = {r['id'] for r in self.report('customer_customers_without_purchases_in_60_days', {})['rows']}
        self.assertIn(lapsed.id, without_30)
        self.assertNotIn(lapsed.id, without_60)
        self.assertNotIn(fresh.id, without_30)

    @requires('sale.report')
    def test_customer_list_covers_ranked_and_buying_customers(self):
        ranked = self.env['res.partner'].create({'name': 'Afk Ranked Customer', 'customer_rank': 1})
        result = self.report('customer_complete_customer_list')
        buyers = {p.id for p, _n in self.ctx.env['sale.report']._read_group(
            [('state', 'not in', ('draft', 'sent', 'cancel')), ('partner_id', '!=', False)] + self.ctx.company_domain(),
            ['partner_id'], ['__count'])}
        customers = buyers | set(self.env['res.partner'].search([
            ('customer_rank', '>', 0), '|', ('company_id', '=', False), ('company_id', 'in', self.ctx.companies.ids)]).ids)
        self.assertEqual(result['count'], len(customers))
        self.assertIn(ranked.id, {r['id'] for r in result['rows']})

    @requires('sale.report')
    def test_segmentation_classes(self):
        result = self.report('customer_customer_segmentation')
        counts = sum(self.kpi(result, f'seg_{k}') for k in 'ABC')
        self.assertEqual(counts, result['count'])
        # A customers come first by sales and make (at least) the first 80% of positive sales
        rows = sorted(result['rows'], key=lambda r: -r['untaxed'])
        seen_b = False
        for row in rows:
            if row['segment'] != 'A':
                seen_b = True
            elif seen_b:
                self.fail("an A customer ranks below a B or C customer")

    # -- suppliers -----------------------------------------------------
    @requires('purchase.report', 'account.move.line')
    def test_supplier_reports_agree_with_purchases(self):
        supplier_wise = self.report('purchase_supplier_wise_purchase')
        for key in ('supplier_top_suppliers', 'supplier_supplier_purchase_history', 'supplier_supplier_wise_product_purchases',
                    'supplier_supplier_performance'):
            self.assertAlmostEqual(self.report(key)['totals']['untaxed'], supplier_wise['totals']['untaxed'], places=2, msg=key)
        self.assertAlmostEqual(self.kpi(self.report('supplier_supplier_list'), 'amount'), supplier_wise['totals']['untaxed'], places=2)
        outstanding = self.report('supplier_supplier_outstanding', {})
        ledger = self.report('accounting_accounts_payable', {'period': 'this_month'})
        self.assertAlmostEqual(self.kpi(outstanding, 'outstanding'), ledger['totals']['closing'], places=2)

    @requires('product.supplierinfo', 'purchase.report')
    def test_supplier_list_includes_price_list_vendors(self):
        vendor = self.env['res.partner'].create({'name': 'Afk Price List Vendor'})
        product = self.env['product.product'].create({'name': 'Afk bought product', 'type': 'consu'})
        self.env['product.supplierinfo'].create({'partner_id': vendor.id, 'product_tmpl_id': product.product_tmpl_id.id,
                                                 'price': 10.0, 'min_qty': 1})
        cheaper = self.env['res.partner'].create({'name': 'Afk Cheaper Vendor'})
        self.env['product.supplierinfo'].create({'partner_id': cheaper.id, 'product_tmpl_id': product.product_tmpl_id.id,
                                                 'price': 8.0, 'min_qty': 1})
        listed = self.report('supplier_supplier_list')
        self.assertIn(vendor.id, {r['id'] for r in listed['rows']})
        prices = self.report('supplier_supplier_price_comparison', {'product_ids': [product.id]})
        self.assertEqual([r['supplier'] for r in prices['rows']], ['Afk Cheaper Vendor', 'Afk Price List Vendor'])
        self.assertAlmostEqual(prices['rows'][1]['vs_best'], 25.0, places=2)

    @requires('purchase.report', 'stock.move')
    def test_supplier_on_time_rate_follows_odoo(self):
        if 'purchase_line_id' not in self.env['stock.move']._fields:
            self.skipTest("purchase_stock not installed")
        filters = {'period': 'custom', 'date_from': str(self.today - timedelta(days=364)), 'date_to': str(self.today)}
        result = self.report('supplier_supplier_performance', filters)
        for row in result['rows']:
            odoo_rate = self.env['res.partner'].browse(row['id']).on_time_rate
            if odoo_rate >= 0:
                self.assertAlmostEqual(row['on_time'], odoo_rate, places=2, msg=row['group'])
            else:
                self.assertIsNone(row['on_time'])

    @requires('account.move', 'purchase.report')
    def test_supplier_payment_history_shows_payments(self):
        bill = self.env['account.move'].search([('move_type', '=', 'in_invoice'), ('state', '=', 'posted'),
                                                ('payment_state', 'in', ('not_paid', 'partial')),
                                                ('company_id', '=', self.env.company.id)], limit=1)
        if not bill:
            self.skipTest("no unpaid vendor bill")
        filters = {'period': 'this_month'}
        before = self.report('supplier_supplier_payment_history', filters)
        residual = abs(bill.amount_residual_signed)
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=bill.ids).create(
            {'payment_date': self.today})._create_payments()
        after = self.report('supplier_supplier_payment_history', filters)
        self.assertEqual(after['count'], before['count'] + 1)
        self.assertAlmostEqual(self.kpi(after, 'paid') - self.kpi(before, 'paid'), residual, places=2)
        self.assertTrue(any(bill.name in row['bills'] for row in after['rows']))
        ledger = self.report('accounting_accounts_payable', filters)
        self.assertAlmostEqual(self.kpi(after, 'paid'), ledger['totals']['settled'], places=2)

    # -- HR ------------------------------------------------------------
    @requires('hr.employee', 'hr.attendance', 'hr.leave', 'hr.expense')
    def test_hr_reports_match_records(self):
        env = self.ctx.env
        employees = env['hr.employee'].search_count(self.ctx.company_domain())
        self.assertEqual(self.report('hr_employee_list', {})['count'], employees)
        department = self.report('hr_department_wise_employee_report')
        self.assertEqual(department['totals']['employees'], employees)
        if 'hr.attendance' in env:
            attendances = env['hr.attendance'].search(self.ctx.date_domain('check_in') + [('state', '!=', 'refused'),
                                                      ('employee_id.company_id', 'in', self.ctx.companies.ids)])
            hours = sum(attendances.mapped('worked_hours'))
            self.assertAlmostEqual(self.report('hr_attendance_report')['totals']['hours'], hours, places=2)
            self.assertAlmostEqual(department['totals']['hours'], hours, places=2)
        if 'hr.leave' in env:
            leaves = env['hr.leave'].search(self.ctx.date_domain('request_date_from', is_datetime=False)
                                            + [('state', '=', 'validate'), ('employee_company_id', 'in', self.ctx.companies.ids)])
            days = sum(leaves.mapped('number_of_days'))
            self.assertAlmostEqual(self.report('hr_leave_report')['totals']['days'], days, places=2)
            self.assertAlmostEqual(department['totals']['leave_days'], days, places=2)
        if 'hr.expense' in env:
            expenses = env['hr.expense'].search(self.ctx.date_domain('date', is_datetime=False) + self.ctx.company_domain()
                                                + [('state', 'not in', ('draft', 'refused'))])
            total = sum(self.ctx.to_currency(e.total_amount, e.company_id) for e in expenses)
            self.assertAlmostEqual(self.report('hr_employee_expense_report')['totals']['total_amount'], total, places=2)
            self.assertAlmostEqual(self.report('hr_employee_wise_expense_analysis')['totals']['total'], total, places=2)

    @requires('hr.attendance')
    def test_attendance_follows_new_check_in(self):
        if 'hr.attendance' not in self.env:
            self.skipTest("hr_attendance not installed")
        employee = self.env['hr.employee'].create({'name': 'Afk Attendance Employee', 'company_id': self.env.company.id})
        start = fields.Datetime.now().replace(microsecond=0) - timedelta(hours=5)
        self.env['hr.attendance'].create({'employee_id': employee.id, 'check_in': start, 'check_out': start + timedelta(hours=4)})
        result = self.report('hr_attendance_report', {'period': 'this_month',
                                                      'employee_ids': [employee.id]})
        self.assertEqual(result['count'], 1)
        self.assertAlmostEqual(result['rows'][0]['hours'], employee.attendance_ids.worked_hours, places=2)

    @requires('hr.employee', 'sale.report')
    def test_roles_and_private_hr_data(self):
        group_user = self.env.ref('base.group_user')
        hr_role = self.env.ref('afkary_advanced_reports.group_reporting_hr')
        hr_reporter = self.env['res.users'].create({
            'name': 'Afk HR Reporter', 'login': 'afk_hr_reporter',
            'group_ids': [Command.set([group_user.id, hr_role.id])],
        })
        engine = self.env['afkary.report.engine'].with_user(hr_reporter)
        result = engine.run_report('hr_employee_list', {})
        keys = {c['key'] for c in result['columns']}
        self.assertNotIn('first_contract_date', keys, "contract dates are for Odoo HR officers only")
        for private in ('private_email', 'private_phone', 'birthday', 'wage', 'private_street'):
            self.assertNotIn(private, keys)
        officer = self.env['res.users'].create({
            'name': 'Afk HR Officer', 'login': 'afk_hr_officer',
            'group_ids': [Command.set([group_user.id, hr_role.id, self.env.ref('hr.group_hr_user').id])],
        })
        keys = {c['key'] for c in self.env['afkary.report.engine'].with_user(officer).run_report('hr_employee_list', {})['columns']}
        self.assertIn('first_contract_date', keys)
        sales = self.env['res.users'].create({
            'name': 'Afk Sales Reporter', 'login': 'afk_sales_reporter',
            'group_ids': [Command.set([group_user.id, self.env.ref('afkary_advanced_reports.group_reporting_sales').id])],
        })
        sales_engine = self.env['afkary.report.engine'].with_user(sales)
        sales_engine.run_report('customer_customer_segmentation', self.filters)
        for key in ('hr_employee_list', 'customer_customer_outstanding_balances', 'supplier_supplier_payment_history'):
            with self.assertRaises(AccessError, msg=key):
                sales_engine.run_report(key, {})
