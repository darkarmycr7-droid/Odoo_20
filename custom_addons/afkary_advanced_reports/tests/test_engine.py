from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

from ..services.period import resolve_period
from ..services.registry import growth


@tagged('post_install', '-at_install')
class TestPeriods(TransactionCase):

    def test_this_month_compares_same_span(self):
        today = date(2026, 12, 13)
        self.assertEqual(resolve_period('this_month', today),
                         (date(2026, 12, 1), today, date(2026, 11, 1), date(2026, 11, 13)))

    def test_last_month_full_months(self):
        today = date(2026, 3, 31)
        self.assertEqual(resolve_period('last_month', today),
                         (date(2026, 2, 1), date(2026, 2, 28), date(2026, 1, 1), date(2026, 1, 31)))

    def test_weeks_follow_language_week_start(self):
        sunday_start = resolve_period('this_week', date(2026, 12, 16), week_start=7)  # a Wednesday
        self.assertEqual(sunday_start[0], date(2026, 12, 13))
        monday_start = resolve_period('last_week', date(2026, 12, 16), week_start=1)
        self.assertEqual(monday_start[:2], (date(2026, 12, 7), date(2026, 12, 13)))

    def test_quarter_and_years(self):
        today = date(2026, 8, 20)
        self.assertEqual(resolve_period('this_quarter', today)[0], date(2026, 7, 1))
        self.assertEqual(resolve_period('last_year', today),
                         (date(2025, 1, 1), date(2025, 12, 31), date(2024, 1, 1), date(2024, 12, 31)))

    def test_custom_range_previous_is_same_length(self):
        result = resolve_period('custom', date(2026, 12, 13), date(2026, 11, 1), date(2026, 11, 30))
        self.assertEqual(result, (date(2026, 11, 1), date(2026, 11, 30), date(2026, 10, 2), date(2026, 10, 31)))


    def test_growth_needs_a_same_sign_base(self):
        self.assertAlmostEqual(growth(150.0, 100.0), 50.0)
        self.assertAlmostEqual(growth(-50.0, -100.0), 50.0)  # loss halved
        self.assertIsNone(growth(100.0, 0.0))
        self.assertIsNone(growth(100.0, -30.0))
        self.assertIsNone(growth(-10.0, 30.0))


@tagged('post_install', '-at_install')
class TestEngineAccess(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plain_user = cls.env['res.users'].create({
            'name': 'No Reporting', 'login': 'afk_no_reporting',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.sales_user = cls.env['res.users'].create({
            'name': 'Reporting Sales', 'login': 'afk_reporting_sales',
            'group_ids': [(6, 0, [
                cls.env.ref('base.group_user').id,
                cls.env.ref('afkary_advanced_reports.group_reporting_sales').id,
            ] + ([cls.env.ref('sales_team.group_sale_salesman_all_leads').id]
                 if cls.env.ref('sales_team.group_sale_salesman_all_leads', raise_if_not_found=False) else []))],
        })

    def engine(self, user):
        return self.env['afkary.report.engine'].with_user(user)

    def test_user_without_reporting_group_is_refused(self):
        with self.assertRaises(AccessError):
            self.engine(self.plain_user).get_catalog()
        with self.assertRaises(AccessError):
            self.engine(self.plain_user).run_report('dashboard', {})

    def test_role_limits_catalog_and_reports(self):
        catalog = self.engine(self.sales_user).get_catalog()
        codes = {category['code'] for category in catalog['categories']}
        self.assertIn('sales', codes)
        self.assertNotIn('accounting', codes)
        self.assertNotIn('hr', codes)
        with self.assertRaises(AccessError):
            self.engine(self.sales_user).get_report_meta('accounting_trial_balance')

    def test_dashboard_hides_figures_outside_roles(self):
        kpis = {k['key'] for k in self.engine(self.sales_user).run_report('dashboard', {'period': 'this_year'})['kpis']}
        self.assertFalse(kpis & {'revenue', 'expenses', 'receivable', 'payable', 'inventory_value'})


@tagged('post_install', '-at_install')
class TestEngineAccuracy(TransactionCase):
    """ Report figures must equal Odoo's own analysis models. """

    def setUp(self):
        super().setUp()
        self.engine = self.env['afkary.report.engine'].with_user(self.env.ref('base.user_admin'))
        self.filters = {'period': 'this_year'}

    def _sale_report_total(self):
        from ..services.context import ReportContext
        ctx = ReportContext(self.engine.env, self.filters)
        domain = ([('state', 'not in', ('draft', 'sent', 'cancel'))] + ctx.company_domain()
                  + ctx.date_domain('date'))
        [(value,)] = ctx.env['sale.report']._read_group(domain, [], ['price_subtotal:sum'])
        return value or 0.0

    def test_dashboard_sales_matches_sales_analysis(self):
        if 'sale.report' not in self.env:
            self.skipTest("sale not installed")
        dashboard = self.engine.run_report('dashboard', self.filters)
        sales = next(k for k in dashboard['kpis'] if k['key'] == 'sales')
        expected = self._sale_report_total()
        if 'paid' not in dict(self.env['sale.report']._fields['state'].selection) and 'report.pos.order' in self.env:
            self.skipTest("POS lines are reported separately without pos_sale")
        self.assertAlmostEqual(sales['value'], expected, places=2)

    def test_period_sales_rows_add_up_to_totals(self):
        if 'sale.report' not in self.env:
            self.skipTest("sale not installed")
        for key in ('sales_daily', 'sales_weekly', 'sales_monthly', 'sales_yearly'):
            result = self.engine.run_report(key, self.filters, 0, 500)
            self.assertAlmostEqual(sum(r['untaxed'] for r in result['rows']), result['totals']['untaxed'], places=2,
                                   msg=key)
            self.assertAlmostEqual(result['totals']['untaxed'], self._sale_report_total(), places=2, msg=key)
            kpi = next(k for k in result['kpis'] if k['key'] == 'untaxed')
            self.assertAlmostEqual(kpi['value'], result['totals']['untaxed'], places=2, msg=key)

    def test_channels_partition_sales(self):
        if 'sale.report' not in self.env:
            self.skipTest("sale not installed")
        total = self.engine.run_report('sales_monthly', self.filters)['totals']['untaxed']
        so = self.engine.run_report('sales_monthly', dict(self.filters, channel='sale'))['totals']['untaxed']
        pos = self.engine.run_report('sales_monthly', dict(self.filters, channel='pos'))['totals']['untaxed']
        self.assertAlmostEqual(so + pos, total, places=2)

    def test_revenue_matches_posted_income_items(self):
        if 'account.move.line' not in self.env:
            self.skipTest("account not installed")
        from ..services.context import ReportContext
        dashboard = self.engine.run_report('dashboard', self.filters)
        revenue = next(k for k in dashboard['kpis'] if k['key'] == 'revenue')
        ctx = ReportContext(self.engine.env, self.filters)
        aml = ctx.env['account.move.line'].with_context(
            currency_translation='cta', date_from=str(ctx.date_from), date_to=str(ctx.date_to))
        [(balance,)] = aml._read_group(
            [('parent_state', '=', 'posted'), ('account_type', 'in', ('income', 'income_other'))]
            + ctx.company_domain() + ctx.date_domain('date', is_datetime=False),
            [], ['consolidation_balance:sum'])
        self.assertAlmostEqual(revenue['value'], -(balance or 0.0), places=2)

    def test_every_available_report_runs(self):
        catalog = self.engine.get_catalog()
        for category in catalog['categories']:
            for report in category['reports']:
                if report['available']:
                    result = self.engine.run_report(report['key'], self.filters)
                    self.assertIn('header', result, report['key'])
