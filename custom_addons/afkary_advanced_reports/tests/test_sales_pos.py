from odoo.tests import TransactionCase, tagged

from ..services.context import ReportContext
from ..services.registry import REPORTS
from .common import available_keys, requires

SALES_GROUPED = ['sales_daily', 'sales_weekly', 'sales_monthly', 'sales_yearly',
                 'sales_customer_wise_sales_report', 'sales_product_wise_sales_report',
                 'sales_category_wise_sales_report', 'sales_salesperson_wise_sales_report',
                 'sales_branch_wise_sales_report']
POS_GROUPED = ['pos_daily_pos_sales', 'pos_monthly_pos_sales', 'pos_hourly_sales_report', 'pos_cashier_wise_sales',
               'pos_product_wise_pos_sales', 'pos_customer_wise_pos_sales', 'pos_branch_wise_pos_performance']


@tagged('post_install', '-at_install')
class TestSalesPosReports(TransactionCase):
    """ Phase B reports reconcile with Odoo's own models. """

    def setUp(self):
        super().setUp()
        self.engine = self.env['afkary.report.engine'].with_user(self.env.ref('base.user_admin'))
        self.filters = {'period': 'this_year'}
        self.ctx = ReportContext(self.engine.env, self.filters)

    def run_all(self, key, filters=None):
        return self.engine.run_report(key, filters or self.filters, 0, 500)

    def test_all_sales_and_pos_reports_run_with_every_option(self):
        for key in available_keys(self.env, 'sales_', 'pos_'):
            meta = self.engine.get_report_meta(key)
            variants = [self.filters]
            for spec in meta['filters']:
                if spec['type'] == 'selection':
                    variants += [dict(self.filters, **{spec['field']: option[0]}) for option in spec['options']]
            for filters in variants:
                result = self.engine.run_report(key, filters)
                self.assertIn('rows', result, key)
                for col in result['columns']:
                    if col.get('sortable'):
                        self.engine.run_report(key, filters, 0, 5, f"{col['sortable']} desc")

    def test_grouped_rows_add_up_to_totals(self):
        if 'sale.report' in self.env:
            for key in SALES_GROUPED:
                result = self.run_all(key)
                for measure in ('untaxed', 'total', 'qty'):
                    self.assertAlmostEqual(sum(r[measure] for r in result['rows']), result['totals'][measure],
                                           places=2, msg=f"{key} {measure}")
        if 'report.pos.order' in self.env:
            for key in POS_GROUPED:
                result = self.run_all(key)
                self.assertAlmostEqual(sum(r['total'] for r in result['rows']), result['totals']['total'],
                                       places=2, msg=key)

    @requires('report.pos.order')
    def test_pos_sales_match_orders_analysis_and_payments(self):
        if 'report.pos.order' not in self.env:
            self.skipTest("point_of_sale not installed")
        env = self.ctx.env
        domain = ([('state', 'not in', ('draft', 'cancel'))] + self.ctx.company_domain()
                  + self.ctx.date_domain('date'))
        [(total,)] = env['report.pos.order']._read_group(domain, [], ['price_total:sum_currency'])
        daily = self.run_all('pos_daily_pos_sales')
        self.assertAlmostEqual(daily['totals']['total'], total or 0.0, places=2)
        [(paid,)] = env['pos.payment']._read_group(
            [('pos_order_id.state', 'not in', ('draft', 'cancel'))] + self.ctx.company_domain()
            + self.ctx.date_domain('payment_date'), [], ['amount:sum_currency'])
        methods = self.run_all('pos_payment_method_report')
        self.assertAlmostEqual(methods['totals']['amount'], paid or 0.0, places=2)
        cash = self.run_all('pos_cash_collection_report')
        cash_kpi = next(k for k in cash['kpis'] if k['key'] == 'net')
        [(cash_paid,)] = env['pos.payment']._read_group(
            [('pos_order_id.state', 'not in', ('draft', 'cancel')), ('payment_method_id.type', '=', 'cash')]
            + self.ctx.company_domain() + self.ctx.date_domain('payment_date'), [], ['amount:sum_currency'])
        self.assertAlmostEqual(cash_kpi['value'], cash_paid or 0.0, places=2)

    @requires('pos.session')
    def test_counted_cash_is_the_statement_end_balance(self):
        if 'pos.session' not in self.env:
            self.skipTest("point_of_sale not installed")
        result = self.run_all('pos_cash_difference_report', dict(self.filters, only_diff='all'))
        sessions = self.env['pos.session'].browse([r['id'] for r in result['rows']])
        Line = self.env['account.bank.statement.line']
        for row, session in zip(result['rows'], sessions):
            self.assertAlmostEqual(row['expected'] + row['difference'], row['counted'], places=2)
            lines = Line.search([('pos_session_id', '=', session.id)])
            # the statement only agrees when every cash line of the session was attached to it
            # (demo sessions sometimes leave a line outside, which the report still counts)
            if session.bank_statement_id and lines and all(l.statement_id == session.bank_statement_id for l in lines):
                self.assertAlmostEqual(row['counted'], session.bank_statement_id.balance_end, places=2,
                                       msg=session.name)
        # demo session closed with a cash loss of 51.49 (journal loss account)
        demo = self.env['pos.session'].search([('name', '=', 'Furniture Shop/00001'), ('state', '=', 'closed')])
        if demo and demo in sessions:
            row = next(r for r in result['rows'] if r['id'] == demo.id)
            self.assertAlmostEqual(row['difference'], -51.49, places=2)

    @requires('pos.order')
    def test_pos_refunds_match_refund_orders(self):
        if 'report.pos.order' not in self.env:
            self.skipTest("point_of_sale not installed")
        result = self.run_all('pos_refund_report')
        refunded = next(k for k in result['kpis'] if k['key'] == 'price_total')['value']
        [(orders_total,)] = self.ctx.env['pos.order']._read_group(
            [('is_refund', '=', True), ('state', 'not in', ('draft', 'cancel'))] + self.ctx.company_domain()
            + self.ctx.date_domain('date_order'), [], ['amount_total:sum_currency'])
        self.assertAlmostEqual(refunded, -(orders_total or 0.0), places=2)

    @requires('sale.report')
    def test_sales_order_count_uses_order_identity(self):
        if 'sale.report' not in self.env:
            self.skipTest("sale not installed")
        result = self.engine.run_report('sales_sales_order_details', self.filters)
        orders = next(k for k in result['kpis'] if k['key'] == 'orders')['value']
        lines = self.ctx.env['sale.report'].search_read(
            [('state', 'not in', ('draft', 'sent', 'cancel'))] + self.ctx.company_domain()
            + self.ctx.date_domain('date'), ['order_reference'])
        self.assertEqual(orders, len({line['order_reference'] for line in lines}))

    def test_comparison_and_period_agree(self):
        if 'sale.report' not in self.env:
            self.skipTest("sale not installed")
        comparison = self.run_all('sales_sales_comparison_report')
        monthly = self.run_all('sales_monthly')
        self.assertAlmostEqual(comparison['totals']['current'], monthly['totals']['untaxed'], places=2)
        previous = self.run_all('sales_monthly', dict(self.filters, period='custom',
                                                      date_from=str(self.ctx.prev_from), date_to=str(self.ctx.prev_to)))
        self.assertAlmostEqual(comparison['totals']['previous'], previous['totals']['untaxed'], places=2)

    @requires('sale.report', 'pos.order')
    def test_pos_role_cannot_open_sales_reports(self):
        pos_user = self.env['res.users'].create({
            'name': 'Reporting POS', 'login': 'afk_reporting_pos',
            'group_ids': [(6, 0, [self.env.ref('base.group_user').id,
                                  self.env.ref('afkary_advanced_reports.group_reporting_pos').id])],
        })
        engine = self.env['afkary.report.engine'].with_user(pos_user)
        codes = {c['code'] for c in engine.get_catalog()['categories']}
        self.assertEqual(codes, {'pos'})
        from odoo.exceptions import AccessError
        with self.assertRaises(AccessError):
            engine.run_report('sales_daily', self.filters)
