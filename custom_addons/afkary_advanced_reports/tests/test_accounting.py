from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

from ..services.accounting import CASH_TYPES, EXPENSE_TYPES, INCOME_TYPES, PL_TYPES
from ..services.context import ReportContext
from ..services.registry import REPORTS


@tagged('post_install', '-at_install')
class TestAccountingReports(TransactionCase):
    """ Financial reports reconcile with journal items and with each other. """

    def setUp(self):
        super().setUp()
        if 'account.move.line' not in self.env:
            self.skipTest("account not installed")
        self.admin = self.env.ref('base.user_admin')
        self.company = self.admin.company_id
        self.engine = self.env['afkary.report.engine'].with_user(self.admin).with_context(
            allowed_company_ids=self.company.ids)
        self.AML = self.env['account.move.line'].with_user(self.admin).with_context(allowed_company_ids=self.company.ids)

    def report(self, key, filters):
        return self.engine.run_report(key, filters, 0, 500)

    def kpi(self, result, key):
        return next(k for k in result['kpis'] if k['key'] == key)['value']

    def row(self, result, row_id):
        return next(r for r in result['rows'] if r['id'] == row_id)

    def balance(self, domain):
        [(value,)] = self.AML._read_group([('parent_state', '=', 'posted'), ('company_id', '=', self.company.id)] + domain,
                                          [], ['balance:sum'])
        return value or 0.0

    def test_all_accounting_reports_run_with_every_option(self):
        multi = self.env['afkary.report.engine'].with_user(self.admin).with_context(
            allowed_company_ids=self.admin.company_ids.ids)
        for key in [k for k in REPORTS if k.startswith('accounting_')]:
            for engine in (self.engine, multi):
                meta = engine.get_report_meta(key)
                variants = [{'period': p} for p in ('this_month', 'this_fiscal_year', 'last_fiscal_year', 'last_year')]
                for spec in meta['filters']:
                    if spec['type'] == 'selection':
                        variants += [{'period': 'this_year', spec['field']: option[0]} for option in spec['options']]
                for filters in variants:
                    result = engine.run_report(key, filters)
                    self.assertIn('rows', result, key)
                    self.assertFalse([n for n in result['notes'] if 'access rights' in n], key)

    def test_balance_sheet_balances(self):
        multi = self.env['afkary.report.engine'].with_user(self.admin).with_context(
            allowed_company_ids=self.admin.company_ids.ids)
        for engine in (self.engine, multi):
            for period in ('this_month', 'last_year', 'this_fiscal_year'):
                result = engine.run_report('accounting_balance_sheet', {'period': period})
                check = self.row(result, 'check')
                self.assertAlmostEqual(check['current'], 0.0, places=2, msg=period)
                self.assertAlmostEqual(check['previous'], 0.0, places=2, msg=period)

    def test_balance_sheet_lines_equal_journal_items(self):
        result = self.report('accounting_balance_sheet', {'period': 'this_month'})
        today = ReportContext(self.engine.env, {'period': 'this_month'}).date_to
        receivable = self.balance([('account_id.account_type', '=', 'asset_receivable'), ('date', '<=', today)])
        self.assertAlmostEqual(self.row(result, 'g_asset_receivable')['current'], receivable, places=2)
        payable = self.balance([('account_id.account_type', '=', 'liability_payable'), ('date', '<=', today)])
        if payable:
            self.assertAlmostEqual(self.row(result, 'g_liability_payable')['current'], -payable, places=2)

    def test_profit_equals_current_year_earnings(self):
        pl = self.report('accounting_profit_and_loss_statement', {'period': 'this_fiscal_year'})
        bs = self.report('accounting_balance_sheet', {'period': 'this_fiscal_year'})
        net = self.row(pl, 'net')['current']
        ctx = ReportContext(self.engine.env, {'period': 'this_fiscal_year'})
        independent = -self.balance([('account_id.account_type', 'in', PL_TYPES), ('date', '>=', ctx.date_from),
                                     ('date', '<=', ctx.date_to)])
        self.assertAlmostEqual(net, independent, places=2)
        unaffected = -self.balance([('account_id.account_type', '=', 'equity_unaffected'), ('date', '>=', ctx.date_from),
                                    ('date', '<=', ctx.date_to)])
        self.assertAlmostEqual(self.row(bs, 'e_current_year')['current'], net + unaffected, places=2)

    def test_income_and_expense_reports_match_profit_and_loss(self):
        filters = {'period': 'this_year'}
        pl = self.report('accounting_profit_and_loss_statement', filters)
        income = self.report('accounting_income_report', filters)
        expense = self.report('accounting_expense_report', filters)
        revenue = self.row(pl, 't_revenue')['current'] + self.row(pl, 't_other_income')['current']
        costs = sum(self.row(pl, f't_{k}')['current'] for k in ('cost', 'expenses', 'depreciation'))
        self.assertAlmostEqual(income['totals']['amount'], revenue, places=2)
        self.assertAlmostEqual(expense['totals']['amount'], costs, places=2)
        self.assertAlmostEqual(self.row(pl, 'net')['current'], revenue - costs, places=2)

    def test_trial_balance(self):
        result = self.report('accounting_trial_balance', {'period': 'this_month'})
        self.assertAlmostEqual(result['totals']['debit'], result['totals']['credit'], places=2)
        self.assertAlmostEqual(result['totals']['closing'], 0.0, places=2)
        # balance sheet accounts: closing = Odoo's own account balance (Chart of Accounts "Balance")
        accounts = self.env['account.account'].with_context(allowed_company_ids=self.company.ids).browse(
            [r['id'] for r in result['rows'] if isinstance(r['id'], int)])
        for account in accounts.filtered(lambda a: a.account_type not in PL_TYPES + ('equity_unaffected',)):
            row = next(r for r in result['rows'] if r['id'] == account.id)
            self.assertAlmostEqual(row['closing'], account.current_balance, places=2, msg=account.display_name)

    def test_general_ledger_runs_into_trial_balance(self):
        filters = {'period': 'this_month'}
        tb = self.report('accounting_trial_balance', filters)
        for row in [r for r in tb['rows'] if isinstance(r['id'], int) and (r['debit'] or r['credit'])][:5]:
            gl = self.report('accounting_general_ledger', dict(filters, account_ids=[row['id']]))
            if gl['count'] > 500:
                continue
            self.assertAlmostEqual(gl['rows'][-1]['balance'], row['closing'], places=2, msg=row['group'])
            self.assertAlmostEqual(gl['totals']['debit'], row['debit'], places=2)

    def test_cash_flow_reaches_closing_cash(self):
        filters = {'period': 'this_year'}
        result = self.report('accounting_cash_flow_statement', filters)
        self.assertAlmostEqual(self.row(result, 'closing')['current'], self.row(result, 'check')['current'], places=2)
        ctx = ReportContext(self.engine.env, filters)
        cash = self.balance([('account_id.account_type', 'in', CASH_TYPES), ('date', '<=', ctx.date_to)])
        self.assertAlmostEqual(self.row(result, 'closing')['current'], cash, places=2)
        bank = self.report('accounting_bank_transactions', filters)
        cash_tx = self.report('accounting_cash_transactions', filters)
        self.assertAlmostEqual(self.kpi(bank, 'balance') + self.kpi(cash_tx, 'balance'), cash, places=2)

    def test_receivables_agree_everywhere(self):
        filters = {'period': 'this_month'}
        ledger = self.report('accounting_accounts_receivable', filters)
        aged = self.report('accounting_aged_receivables', filters)
        outstanding = self.report('accounting_customer_outstanding_report', {})
        bs = self.report('accounting_balance_sheet', filters)
        self.assertAlmostEqual(ledger['totals']['closing'], self.row(bs, 'g_asset_receivable')['current'], places=2)
        self.assertAlmostEqual(aged['totals']['total'], ledger['totals']['closing'], places=2)
        self.assertAlmostEqual(self.kpi(outstanding, 'outstanding'), ledger['totals']['closing'], places=2)
        self.assertAlmostEqual(aged['totals']['overdue'], ledger['totals']['overdue'], places=2)

    def test_payables_agree_everywhere(self):
        filters = {'period': 'this_month'}
        ledger = self.report('accounting_accounts_payable', filters)
        supplier = self.report('purchase_supplier_payment_report', filters)
        aged = self.report('accounting_aged_payables', filters)
        outstanding = self.report('accounting_supplier_outstanding_report', {})
        self.assertAlmostEqual(supplier['totals']['closing'], ledger['totals']['closing'], places=2)
        self.assertAlmostEqual(aged['totals']['total'], ledger['totals']['closing'], places=2)
        self.assertAlmostEqual(self.kpi(outstanding, 'outstanding'), ledger['totals']['closing'], places=2)

    def test_aged_receivables_at_a_past_date(self):
        today = fields.Date.context_today(self.admin)
        yesterday = today - timedelta(days=1)
        invoice = self.env['account.move'].search([('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),
                                                   ('payment_state', '=', 'not_paid'), ('date', '<=', yesterday),
                                                   ('company_id', '=', self.company.id)], order='date desc', limit=1)
        if not invoice:
            self.skipTest("no unpaid invoice dated before today")
        custom = {'period': 'custom', 'date_from': str(yesterday.replace(day=1)), 'date_to': str(yesterday)}
        before = self.report('accounting_aged_receivables', custom)['totals']['total']
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=invoice.ids).create(
            {'payment_date': today})._create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))
        # as of yesterday the invoice was still open: the aged balance must not change
        self.assertAlmostEqual(self.report('accounting_aged_receivables', custom)['totals']['total'], before, places=2)
        now = self.report('accounting_aged_receivables', {'period': 'this_month'})
        ledger = self.report('accounting_accounts_receivable', {'period': 'this_month'})
        self.assertAlmostEqual(now['totals']['total'], ledger['totals']['closing'], places=2)

    def test_tax_report_matches_tax_lines(self):
        filters = {'period': 'this_year'}
        ctx = ReportContext(self.engine.env, filters)
        result = self.report('accounting_tax_report', filters)
        dated = [('date', '>=', ctx.date_from), ('date', '<=', ctx.date_to)]
        collected = -self.balance([('tax_line_id.type_tax_use', '=', 'sale')] + dated)
        deductible = self.balance([('tax_line_id.type_tax_use', '=', 'purchase')] + dated)
        self.assertAlmostEqual(self.kpi(result, 'collected'), collected, places=2)
        self.assertAlmostEqual(self.kpi(result, 'deductible'), deductible, places=2)

    def test_draft_entries_only_on_request(self):
        posted = self.report('accounting_journal_entries', {'period': 'this_year'})
        everything = self.report('accounting_journal_entries', {'period': 'this_year', 'move_state': 'all'})
        Move = self.env['account.move'].with_context(allowed_company_ids=self.company.ids)
        ctx = ReportContext(self.engine.env, {'period': 'this_year'})
        dated = [('company_id', '=', self.company.id), ('date', '>=', ctx.date_from), ('date', '<=', ctx.date_to)]
        self.assertEqual(posted['count'], Move.search_count(dated + [('state', '=', 'posted')]))
        self.assertEqual(everything['count'], Move.search_count(dated + [('state', 'in', ('posted', 'draft'))]))

    def test_accounting_access(self):
        group_user = self.env.ref('base.group_user')
        sales = self.env['res.users'].create({
            'name': 'Reporting Sales', 'login': 'afk_acc_sales',
            'group_ids': [Command.set([group_user.id, self.env.ref('afkary_advanced_reports.group_reporting_sales').id])],
        })
        with self.assertRaises(AccessError):
            self.env['afkary.report.engine'].with_user(sales).run_report('accounting_balance_sheet', {})
        # finance reporting role without any accounting rights in Odoo: a note, no figures
        finance = self.env['res.users'].create({
            'name': 'Reporting Finance', 'login': 'afk_acc_finance',
            'group_ids': [Command.set([group_user.id, self.env.ref('afkary_advanced_reports.group_reporting_finance').id])],
        })
        result = self.env['afkary.report.engine'].with_user(finance).run_report('accounting_balance_sheet', {})
        self.assertFalse(result['rows'])
        self.assertTrue([n for n in result['notes'] if 'access rights' in n])
