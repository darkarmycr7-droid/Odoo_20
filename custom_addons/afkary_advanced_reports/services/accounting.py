""" Accounting and financial reports.

Everything is computed from journal items (account.move.line) by accounting
date, posted entries only unless the "Entries" filter includes drafts. Odoo 20
Community has no financial statements of its own (the account_reports engine is
Enterprise), so the statements are built from account types, the classification
Odoo's own Profit and Loss and Balance Sheet use.

Currencies: amounts are in each company's currency on the journal items. When
the selected companies use different currencies they are translated into the
report currency with Odoo's own method (``consolidation_balance`` with
``currency_translation='cta'``): balance sheet accounts at the closing rate,
income and expenses at the average rate of the period, equity at historical
rates. The translation difference is shown as "Currency translation
adjustment", so the balance sheet still balances.

Odoo access rights apply: users without accounting access get a note, not data.
"""
from collections import defaultdict
from datetime import timedelta

from odoo import fields
from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio, sum_by_company
from .period import tr
from .registry import BaseReport, growth, register

_lt = LazyTranslate(__name__)

INCOME_TYPES = ('income', 'income_other')
EXPENSE_TYPES = ('expense', 'expense_depreciation', 'expense_direct_cost')
PL_TYPES = INCOME_TYPES + EXPENSE_TYPES
# accounts without an initial balance: profit and loss, and the unaffected earnings account
NO_INITIAL_BALANCE = PL_TYPES + ('equity_unaffected',)
CASH_TYPES = ('asset_cash',)

TYPE_LABELS = {
    'asset_cash': _lt("Bank and Cash"),
    'asset_receivable': _lt("Receivables"),
    'asset_current': _lt("Current Assets"),
    'asset_prepayments': _lt("Prepayments"),
    'asset_fixed': _lt("Fixed Assets"),
    'asset_non_current': _lt("Non-current Assets"),
    'liability_payable': _lt("Payables"),
    'liability_credit_card': _lt("Credit Cards"),
    'liability_current': _lt("Current Liabilities"),
    'liability_non_current': _lt("Non-current Liabilities"),
    'equity': _lt("Capital and Reserves"),
    'equity_retained': _lt("Retained Earnings"),
}


def money(value):
    return value or 0.0


class AccountingMixin:
    required_models = ('account.move.line',)
    filters = ('period', 'company', 'branch', 'journal', 'move_state')

    @classmethod
    def selection_options(cls, env, name):
        if name == 'move_state':
            return [['posted', env._("Posted entries")], ['all', env._("Posted and draft entries")]]
        return []

    @property
    def states(self):
        return ('posted', 'draft') if self.ctx.raw.get('move_state') == 'all' else ('posted',)

    def aml_domain(self):
        ctx = self.ctx
        return ([('parent_state', 'in', self.states), ('account_id', '!=', False)] + ctx.company_domain()
                + ctx.in_domain('journal_ids', 'journal_id'))

    def aml_env(self, date_from=None, date_to=None, translation='cta'):
        """ Journal items in an environment translating amounts into the report currency. """
        return self.ctx.company_env['account.move.line'].with_context(
            currency_translation=translation,
            date_from=fields.Date.to_string(date_from) if date_from else False,
            date_to=fields.Date.to_string(date_to or self.ctx.date_to),
        )

    def dated(self, date_from=None, date_to=None, before=None):
        domain = []
        if date_from:
            domain.append(('date', '>=', date_from))
        if date_to:
            domain.append(('date', '<=', date_to))
        if before:
            domain.append(('date', '<', before))
        return domain

    def types(self, types):
        return [('account_id.account_type', 'in', list(types))]

    def by_account(self, domain, date_from=None, date_to=None, aggregates=('consolidation_balance:sum',),
                   translation='cta'):
        result = {}
        for account, *values in self.aml_env(date_from, date_to, translation)._read_group(domain, ['account_id'], list(aggregates)):
            result[account] = values if len(values) > 1 else money(values[0])
        return result

    def total(self, domain, date_from=None, date_to=None, translation='cta'):
        [(value,)] = self.aml_env(date_from, date_to, translation)._read_group(domain, [], ['consolidation_balance:sum'])
        return money(value)

    def account_label(self, account):
        """ "code name", the code as seen by a company the account belongs to (codes are per company in Odoo 20). """
        code = self.account_code(account)
        return f"{code} {account.name}" if code else account.name

    def account_code(self, account):
        company = (account.company_ids & self.ctx.companies)[:1] or account.company_ids[:1]
        return (account.with_company(company).code if company else account.code) or ''

    def aml_drill(self, name, domain):
        return self.act_window(name, 'account.move.line', domain, views=('list', 'form'),
                               context={'search_default_group_by_account': 0})

    def currency_note(self):
        if self.ctx.mixed_currencies:
            return [self.env._("Companies with different currencies are translated into %s: balance sheet accounts "
                               "at the closing rate, income and expenses at the period's average rate, equity at "
                               "historical rates (Odoo's currency translation method).", self.ctx.currency.name)]
        return []

    def state_note(self):
        if 'draft' in self.states:
            return [self.env._("Draft entries are included: these figures are provisional.")]
        return []

    def statement_payload(self, rows, columns, kpis=None, charts=None, notes=None):
        return {
            'kpis': kpis or [], 'charts': charts or [], 'columns': columns, 'rows': rows, 'totals': {},
            'count': len(rows), 'offset': 0, 'limit': max(len(rows), 1),
            'notes': (notes or []) + self.currency_note() + self.state_note(),
        }


def line(key, label, current=None, previous=None, style=None, level=0, drill=None, **extra):
    row = {'id': key, 'group': label, 'current': current, 'previous': previous, '_style': style, '_level': level,
           '_drill': drill}
    if current is not None and previous is not None:
        row['change'] = current - previous
        row['growth'] = growth(current, previous)
    row.update(extra)
    return row


# ----------------------------------------------------------------------
# Profit and Loss
# ----------------------------------------------------------------------
PL_SECTIONS = (
    ('revenue', _lt("Revenue"), ('income',), -1),
    ('cost', _lt("Cost of Revenue"), ('expense_direct_cost',), 1),
    ('gross', _lt("Gross Profit"), None, None),
    ('other_income', _lt("Other Income"), ('income_other',), -1),
    ('expenses', _lt("Operating Expenses"), ('expense',), 1),
    ('depreciation', _lt("Depreciation"), ('expense_depreciation',), 1),
    ('net', _lt("Net Profit"), None, None),
)


@register
class ProfitAndLoss(AccountingMixin, BaseReport):
    key = 'accounting_profit_and_loss_statement'
    title = _lt("Profit and Loss Statement")

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        base = self.aml_domain() + self.types(PL_TYPES)
        current = self.by_account(base + self.dated(ctx.date_from, ctx.date_to), ctx.date_from, ctx.date_to)
        previous = self.by_account(base + self.dated(ctx.prev_from, ctx.prev_to), ctx.prev_from, ctx.prev_to)
        totals = {}
        rows = []
        for key, label, types, sign in PL_SECTIONS:
            if types is None:
                continue
            accounts = sorted({a for a in (*current, *previous) if a.account_type in types}, key=self.account_code)
            cur = sum(sign * current.get(a, 0.0) for a in accounts)
            prev = sum(sign * previous.get(a, 0.0) for a in accounts)
            totals[key] = (cur, prev)
        revenue = totals['revenue']
        for key, label, types, sign in PL_SECTIONS:
            name = tr(env, label)
            if types is None:
                if key == 'gross':
                    cur = totals['revenue'][0] - totals['cost'][0]
                    prev = totals['revenue'][1] - totals['cost'][1]
                else:
                    cur = (totals['revenue'][0] - totals['cost'][0] + totals['other_income'][0]
                           - totals['expenses'][0] - totals['depreciation'][0])
                    prev = (totals['revenue'][1] - totals['cost'][1] + totals['other_income'][1]
                            - totals['expenses'][1] - totals['depreciation'][1])
                totals[key] = (cur, prev)
                rows.append(line(key, name, cur, prev, style='total', pct=ratio(cur, revenue[0], 100.0)))
                continue
            rows.append(line(f"h_{key}", name, style='section'))
            accounts = sorted({a for a in (*current, *previous) if a.account_type in types}, key=self.account_code)
            for account in accounts:
                cur, prev = sign * current.get(account, 0.0), sign * previous.get(account, 0.0)
                rows.append(line(f"a_{account.id}", self.account_label(account), cur, prev, level=1,
                                 pct=ratio(cur, revenue[0], 100.0),
                                 drill=self.aml_drill(self.account_label(account), base + [('account_id', '=', account.id)]
                                                      + self.dated(ctx.date_from, ctx.date_to))))
            cur, prev = totals[key]
            rows.append(line(f"t_{key}", env._("Total %s", name), cur, prev, style='subtotal',
                             pct=ratio(cur, revenue[0], 100.0)))
        net, gross = totals['net'], totals['gross']
        columns = [
            column('group', env._("Account"), 'char'),
            column('current', f"{ctx.fmt_date(ctx.date_from)} – {ctx.fmt_date(ctx.date_to)}", 'monetary'),
            column('pct', env._("% of Revenue"), 'percent'),
            column('previous', f"{ctx.fmt_date(ctx.prev_from)} – {ctx.fmt_date(ctx.prev_to)}", 'monetary'),
            column('change', env._("Change"), 'monetary'),
            column('growth', env._("Change %"), 'percent'),
        ]
        kpis = [
            {'key': 'revenue', 'label': env._("Revenue"), 'unit': 'monetary', 'value': revenue[0], 'previous': revenue[1],
             'growth': growth(revenue[0], revenue[1]), 'comparable': True},
            {'key': 'gross', 'label': env._("Gross Profit"), 'unit': 'monetary', 'value': gross[0], 'previous': gross[1],
             'growth': growth(gross[0], gross[1]), 'comparable': True},
            {'key': 'net', 'label': env._("Net Profit"), 'unit': 'monetary', 'value': net[0], 'previous': net[1],
             'growth': growth(net[0], net[1]), 'comparable': True},
            {'key': 'margin', 'label': env._("Net Margin"), 'unit': 'percent', 'value': ratio(net[0], revenue[0], 100.0),
             'comparable': False},
        ]
        chart_keys = ('revenue', 'cost', 'other_income', 'expenses', 'depreciation', 'net')
        labels = {k: tr(env, l) for k, l, *_r in PL_SECTIONS}
        charts = [{
            'key': 'pl', 'title': env._("Profit and loss, this period vs previous"), 'subtitle': ctx.period_label,
            'type': 'hbar', 'unit': 'monetary', 'labels': [labels[k] for k in chart_keys],
            'datasets': [{'label': env._("This period"), 'data': [totals[k][0] for k in chart_keys], 'slot': 1},
                         {'label': env._("Previous period"), 'data': [totals[k][1] for k in chart_keys], 'slot': 2}],
        }]
        return self.statement_payload(rows, columns, kpis, charts, [env._(
            "Posted journal items on income and expense accounts by accounting date, grouped by account type "
            "(the classification of Odoo's Profit and Loss). Net profit is accounting profit, not sales margin.")])


# ----------------------------------------------------------------------
# Balance Sheet
# ----------------------------------------------------------------------
BS_SECTIONS = (
    ('assets', _lt("Assets"), ('asset_cash', 'asset_receivable', 'asset_current', 'asset_prepayments',
                               'asset_fixed', 'asset_non_current'), 1),
    ('liabilities', _lt("Liabilities"), ('liability_payable', 'liability_credit_card', 'liability_current',
                                         'liability_non_current'), -1),
    ('equity', _lt("Equity"), ('equity', 'equity_retained'), -1),
)
CURRENT_ASSETS = ('asset_cash', 'asset_receivable', 'asset_current', 'asset_prepayments')
CURRENT_LIABILITIES = ('liability_payable', 'liability_credit_card', 'liability_current')


class BalancePosition:
    """ Balances of every account at a date, with the earnings split as Odoo does. """

    def position(self, as_of):
        ctx = self.ctx
        base = self.aml_domain()
        fy_start = ctx.fiscal_year(as_of)[0]
        balances = self.by_account(base + self.dated(date_to=as_of) + [('account_id.account_type', 'not in', NO_INITIAL_BALANCE)],
                                   date_to=as_of)
        earnings_types = self.types(NO_INITIAL_BALANCE)
        current_year = -self.total(base + earnings_types + self.dated(fy_start, as_of), date_to=as_of)
        previous_years = -self.total(base + earnings_types + self.dated(before=fy_start), date_to=as_of)
        # Sum of every translated balance: 0 in a single currency, the translation difference otherwise
        cta = self.total(base + self.dated(date_to=as_of), date_to=as_of)
        return balances, current_year, previous_years, cta


@register
class BalanceSheet(AccountingMixin, BalancePosition, BaseReport):
    key = 'accounting_balance_sheet'
    title = _lt("Balance Sheet")

    def snapshot_label(self):
        return self.env._("As of %(date)s, compared with %(previous)s", date=self.ctx.fmt_date(self.ctx.date_to),
                          previous=self.ctx.fmt_date(self.ctx.prev_to))

    snapshot = True

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        cur_bal, cur_cy, cur_py, cur_cta = self.position(ctx.date_to)
        prev_bal, prev_cy, prev_py, prev_cta = self.position(ctx.prev_to)
        base = self.aml_domain()
        rows, totals = [], {}
        for key, label, types, sign in BS_SECTIONS:
            name = tr(env, label)
            rows.append(line(f"h_{key}", name, style='section'))
            section_cur = section_prev = 0.0
            for account_type in types:
                accounts = sorted({a for a in (*cur_bal, *prev_bal) if a.account_type == account_type}, key=self.account_code)
                if not accounts:
                    continue
                type_cur = sum(sign * cur_bal.get(a, 0.0) for a in accounts)
                type_prev = sum(sign * prev_bal.get(a, 0.0) for a in accounts)
                rows.append(line(f"g_{account_type}", tr(env, TYPE_LABELS[account_type]), type_cur, type_prev,
                                 style='subtotal', level=1))
                for account in accounts:
                    rows.append(line(f"a_{account.id}", self.account_label(account), sign * cur_bal.get(account, 0.0),
                                     sign * prev_bal.get(account, 0.0), level=2,
                                     drill=self.aml_drill(self.account_label(account),
                                                          base + [('account_id', '=', account.id)] + self.dated(date_to=ctx.date_to))))
                section_cur += type_cur
                section_prev += type_prev
            if key == 'equity':
                earnings = (
                    ('previous_years', env._("Previous Years Unallocated Earnings"), cur_py, prev_py),
                    ('current_year', env._("Current Year Earnings"), cur_cy, prev_cy),
                )
                for ekey, elabel, ecur, eprev in earnings:
                    rows.append(line(f"e_{ekey}", elabel, ecur, eprev, style='subtotal', level=1))
                    section_cur += ecur
                    section_prev += eprev
                if not ctx.currency.is_zero(cur_cta) or not ctx.currency.is_zero(prev_cta):
                    rows.append(line('cta', env._("Currency Translation Adjustment"), cur_cta, prev_cta,
                                     style='subtotal', level=1))
                    section_cur += cur_cta
                    section_prev += prev_cta
            totals[key] = (section_cur, section_prev)
            rows.append(line(f"t_{key}", env._("Total %s", name), section_cur, section_prev, style='total'))
        le_cur = totals['liabilities'][0] + totals['equity'][0]
        le_prev = totals['liabilities'][1] + totals['equity'][1]
        rows.append(line('t_le', env._("Total Liabilities and Equity"), le_cur, le_prev, style='total'))
        rows.append(line('check', env._("Check: Assets − (Liabilities + Equity)"), totals['assets'][0] - le_cur,
                         totals['assets'][1] - le_prev, style='check'))

        def type_sum(balances, types, sign):
            return sum(sign * v for a, v in balances.items() if a.account_type in types)
        ca, cl = type_sum(cur_bal, CURRENT_ASSETS, 1), type_sum(cur_bal, CURRENT_LIABILITIES, -1)
        columns = [column('group', env._("Account"), 'char'),
                   column('current', ctx.fmt_date(ctx.date_to), 'monetary'),
                   column('previous', ctx.fmt_date(ctx.prev_to), 'monetary'),
                   column('change', env._("Change"), 'monetary'),
                   column('growth', env._("Change %"), 'percent')]
        kpis = [
            {'key': 'assets', 'label': env._("Total Assets"), 'unit': 'monetary', 'value': totals['assets'][0],
             'previous': totals['assets'][1], 'growth': growth(totals['assets'][0], totals['assets'][1]), 'comparable': True},
            {'key': 'liabilities', 'label': env._("Total Liabilities"), 'unit': 'monetary', 'value': totals['liabilities'][0],
             'previous': totals['liabilities'][1], 'growth': growth(totals['liabilities'][0], totals['liabilities'][1]),
             'comparable': True, 'higher_is_better': False},
            {'key': 'equity', 'label': env._("Total Equity"), 'unit': 'monetary', 'value': totals['equity'][0],
             'previous': totals['equity'][1], 'growth': growth(totals['equity'][0], totals['equity'][1]), 'comparable': True},
            {'key': 'current_ratio', 'label': env._("Current Ratio"), 'unit': 'float', 'value': ratio(ca, cl),
             'comparable': False},
        ]
        return self.statement_payload(rows, columns, kpis, [], [env._(
            "Cumulative balances of every posted journal item up to each date. Earnings are split at the start of "
            "the fiscal year (current year vs previous years), as in Odoo's Balance Sheet.")])


# ----------------------------------------------------------------------
# Cash flow (direct method)
# ----------------------------------------------------------------------
@register
class CashFlow(AccountingMixin, BaseReport):
    key = 'accounting_cash_flow_statement'
    title = _lt("Cash Flow Statement")
    filters = ('period', 'company', 'branch', 'move_state')

    def classify(self, account, tags):
        if tags.get('financing') in account.tag_ids:
            return 'financing'
        if tags.get('investing') in account.tag_ids:
            return 'investing'
        if tags.get('operating') in account.tag_ids:
            return 'operating_other'
        kind = account.account_type
        if kind == 'asset_receivable':
            return 'customers'
        if kind == 'liability_payable':
            return 'suppliers'
        if kind in PL_TYPES:
            return 'operating_pl'
        if kind in ('asset_fixed', 'asset_non_current'):
            return 'investing'
        if kind in ('liability_non_current', 'equity', 'equity_retained', 'equity_unaffected'):
            return 'financing'
        return 'operating_other'

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        base = self.aml_domain()
        # all at the closing rate so that opening + flows = closing exactly
        tr_mode = 'current'
        cash = self.types(CASH_TYPES)
        opening = self.total(base + cash + self.dated(before=ctx.date_from), translation=tr_mode)
        closing = self.total(base + cash + self.dated(date_to=ctx.date_to), translation=tr_mode)
        counterparts = self.by_account(
            base + self.dated(ctx.date_from, ctx.date_to)
            + [('move_id.line_ids.account_id.account_type', 'in', list(CASH_TYPES)),
               ('account_id.account_type', 'not in', list(CASH_TYPES))],
            translation=tr_mode)
        tags = {key: env.ref(f'account.account_tag_{key}', raise_if_not_found=False)
                for key in ('operating', 'investing', 'financing')}
        flows = defaultdict(float)
        by_kind = defaultdict(list)
        for account, balance in counterparts.items():
            kind = self.classify(account, tags)
            flows[kind] += -balance
            by_kind[kind].append((account, -balance))
        operating = flows['customers'] + flows['suppliers'] + flows['operating_pl'] + flows['operating_other']
        net = operating + flows['investing'] + flows['financing']
        rows = [line('opening', env._("Cash and cash equivalents, beginning of period"), opening, style='total'),
                line('h_operating', env._("Operating activities"), style='section')]
        for kind, label in (('customers', env._("Received from customers")), ('suppliers', env._("Paid to suppliers")),
                            ('operating_pl', env._("Other income and expenses paid or received")),
                            ('operating_other', env._("Other operating items (taxes, outstanding payments, suspense…)"))):
            rows.append(line(kind, label, flows[kind], level=1,
                             drill=self.flow_drill(label, [a.id for a, _v in by_kind[kind]])))
        rows.append(line('t_operating', env._("Net cash from operating activities"), operating, style='subtotal'))
        for kind, label in (('investing', env._("Investing activities")), ('financing', env._("Financing activities"))):
            rows.append(line(f"h_{kind}", label, style='section'))
            for account, value in sorted(by_kind[kind], key=lambda x: self.account_code(x[0])):
                rows.append(line(f"a_{account.id}", self.account_label(account), value, level=1,
                                 drill=self.flow_drill(self.account_label(account), [account.id])))
            rows.append(line(f"t_{kind}", env._("Net cash from %s", label.lower()), flows[kind], style='subtotal'))
        rows += [line('net', env._("Net change in cash"), net, style='total'),
                 line('closing', env._("Cash and cash equivalents, end of period"), opening + net, style='total'),
                 line('check', env._("Check: bank and cash account balances at end of period"), closing, style='check')]
        columns = [column('group', env._("Cash Flow"), 'char'),
                   column('current', f"{ctx.fmt_date(ctx.date_from)} – {ctx.fmt_date(ctx.date_to)}", 'monetary')]
        kpis = [
            {'key': 'operating', 'label': env._("Operating Cash Flow"), 'unit': 'monetary', 'value': operating, 'comparable': False},
            {'key': 'net', 'label': env._("Net Change in Cash"), 'unit': 'monetary', 'value': net, 'comparable': False},
            {'key': 'closing', 'label': env._("Cash at End of Period"), 'unit': 'monetary', 'value': closing, 'comparable': False},
        ]
        payload = self.statement_payload(rows, columns, kpis, [], [env._(
            "Direct method: every posted entry on a bank or cash account (Odoo account type \"Bank and Cash\") in the "
            "period, classified by its counterpart accounts. Accounts tagged Operating, Investing or Financing in the "
            "chart of accounts follow their tag. Payments still on outstanding accounts (not yet matched with the bank "
            "statement) are not cash yet.")])
        if ctx.mixed_currencies:
            payload['notes'].append(env._("All amounts use the closing rate, so that the statement adds up."))
        return payload

    def flow_drill(self, name, account_ids):
        if not account_ids:
            return None
        ctx = self.ctx
        return self.aml_drill(name, self.aml_domain() + self.dated(ctx.date_from, ctx.date_to)
                              + [('move_id.line_ids.account_id.account_type', 'in', list(CASH_TYPES)),
                                 ('account_id', 'in', account_ids)])


# ----------------------------------------------------------------------
# Trial balance and general ledger
# ----------------------------------------------------------------------
@register
class TrialBalance(AccountingMixin, BaseReport):
    key = 'accounting_trial_balance'
    title = _lt("Trial Balance")

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        base = self.aml_domain()
        date_from, date_to = ctx.date_from, ctx.date_to
        fy_start = ctx.fiscal_year(date_from)[0]
        with_initial = [('account_id.account_type', 'not in', NO_INITIAL_BALANCE)]
        without_initial = self.types(NO_INITIAL_BALANCE)
        opening = self.by_account(base + with_initial + self.dated(before=date_from), date_to=date_to)
        for account, value in self.by_account(base + without_initial + self.dated(fy_start, date_from - timedelta(days=1)),
                                              date_to=date_to).items():
            opening[account] = opening.get(account, 0.0) + value
        earlier_earnings = self.total(base + without_initial + self.dated(before=fy_start), date_to=date_to)
        period = self.by_account(base + self.dated(date_from, date_to), date_to=date_to,
                                 aggregates=('consolidation_debit:sum', 'consolidation_credit:sum'))
        accounts = sorted(set(opening) | set(period), key=self.account_code)
        rows = []
        for account in accounts:
            debit, credit = (money(v) for v in period.get(account, (0.0, 0.0)))
            start = opening.get(account, 0.0)
            if not any((start, debit, credit)):
                continue
            rows.append({'id': account.id, 'group': self.account_label(account), 'opening': start, 'debit': debit,
                         'credit': credit, 'closing': start + debit - credit,
                         '_drill': self.aml_drill(self.account_label(account),
                                                  base + [('account_id', '=', account.id)] + self.dated(date_from, date_to))})
        if not ctx.currency.is_zero(earlier_earnings):
            rows.append({'id': 'earnings', 'group': env._("Undistributed Profits/Losses (previous fiscal years)"),
                         'opening': earlier_earnings, 'debit': 0.0, 'credit': 0.0, 'closing': earlier_earnings})
        totals = {k: sum(r[k] for r in rows) for k in ('opening', 'debit', 'credit', 'closing')}
        if not ctx.currency.is_zero(totals['closing']):
            # translation difference between rates (mixed currencies only)
            rows.append({'id': 'cta', 'group': env._("Currency Translation Adjustment"), 'opening': -totals['opening'],
                         'debit': 0.0, 'credit': 0.0, 'closing': -totals['closing'], '_style': 'subtotal'})
            totals['opening'], totals['closing'] = 0.0, 0.0
        page = rows[offset:offset + limit]
        return {
            'kpis': [
                {'key': 'debit', 'label': env._("Total Debit"), 'unit': 'monetary', 'value': totals['debit'], 'comparable': False},
                {'key': 'credit', 'label': env._("Total Credit"), 'unit': 'monetary', 'value': totals['credit'], 'comparable': False},
                {'key': 'difference', 'label': env._("Debit − Credit"), 'unit': 'monetary',
                 'value': totals['debit'] - totals['credit'], 'comparable': False},
                {'key': 'accounts', 'label': env._("Accounts"), 'unit': 'number', 'value': len(rows), 'comparable': False},
            ],
            'columns': [column('group', env._("Account"), 'char'),
                        column('opening', env._("Opening Balance"), 'monetary', total=True),
                        column('debit', env._("Debit"), 'monetary', total=True),
                        column('credit', env._("Credit"), 'monetary', total=True),
                        column('closing', env._("Closing Balance"), 'monetary', total=True)],
            'rows': page, 'totals': totals, 'count': len(rows),
            'notes': [env._("Opening balances: balance sheet accounts include all earlier entries; income and expense "
                            "accounts start at the beginning of the fiscal year, earlier results being shown as "
                            "undistributed profits/losses. Debits always equal credits.")]
                     + self.currency_note() + self.state_note(),
        }


@register
class GeneralLedger(AccountingMixin, DetailReport):
    key = 'accounting_general_ledger'
    title = _lt("General Ledger")
    model = 'account.move.line'
    filters = ('period', 'company', 'branch', 'journal', 'account', 'customer', 'move_state')
    filter_labels = {'customer': _lt("Partner")}
    default_order = 'account_id, date, id'
    currency_field = 'company_currency_id'
    page_size = 200
    fields_spec = (
        ('account_id', _lt("Account"), 'char', False),
        ('date', _lt("Date"), 'date', False),
        ('move_name', _lt("Entry"), 'char', False),
        ('journal_id', _lt("Journal"), 'char', False),
        ('partner_id', _lt("Partner"), 'char', False),
        ('name', _lt("Label"), 'char', False),
        ('debit', _lt("Debit"), 'monetary', True),
        ('credit', _lt("Credit"), 'monetary', True),
    )
    extra_fields = ('move_id', 'balance', 'company_id', 'date')

    def domain(self, previous=False):
        ctx = self.ctx
        return (self.aml_domain() + self.dated(*((ctx.prev_from, ctx.prev_to) if previous else (ctx.date_from, ctx.date_to)))
                + ctx.in_domain('account_ids', 'account_id') + ctx.in_domain('partner_ids', 'partner_id'))

    def sortable(self, key):
        return None  # the running balance only makes sense in ledger order

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['move_id'][0],
                'views': [[False, 'form']], 'target': 'current'}

    def opening(self, account_ids, company_id, before):
        """ Opening balance per account of one company (company currency). """
        ctx = self.ctx
        fy_start = ctx.fiscal_year(ctx.date_from)[0]
        base = ([('parent_state', 'in', self.states), ('company_id', '=', company_id), ('account_id', 'in', account_ids)]
                + ctx.in_domain('journal_ids', 'journal_id') + ctx.in_domain('partner_ids', 'partner_id'))
        AML = self.env['account.move.line']
        result = defaultdict(float)
        for account, balance in AML._read_group(base + [('account_id.account_type', 'not in', NO_INITIAL_BALANCE)]
                                                + before, ['account_id'], ['balance:sum']):
            result[account.id] += money(balance)
        for account, balance in AML._read_group(base + [('account_id.account_type', 'in', NO_INITIAL_BALANCE),
                                                        ('date', '>=', fy_start)] + before, ['account_id'], ['balance:sum']):
            result[account.id] += money(balance)
        return result

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, None)
        env, ctx = self.env, self.ctx
        records = {r['id']: r for r in env['account.move.line'].browse([row['id'] for row in result['rows']]).read(
            ['account_id', 'company_id', 'balance', 'date'])}
        running = {}
        for row in result['rows']:
            rec = records[row['id']]
            key = (rec['account_id'][0], rec['company_id'][0])
            if key not in running:
                # opening + period lines before this one in ledger order
                before = ['|', ('date', '<', rec['date']), '&', ('date', '=', rec['date']), ('id', '<', rec['id'])]
                start = self.opening([key[0]], key[1], [('date', '<', ctx.date_from)]).get(key[0], 0.0)
                [(moved,)] = env['account.move.line']._read_group(
                    self.domain() + [('account_id', '=', key[0]), ('company_id', '=', key[1])] + before, [], ['balance:sum'])
                running[key] = start + money(moved)
            running[key] += rec['balance']
            row['balance'] = running[key]
        result['columns'].append(column('balance', env._("Balance"), 'monetary'))
        domain = self.domain()
        [(debit, credit)] = self.aml_env(ctx.date_from, ctx.date_to)._read_group(
            domain, [], ['consolidation_debit:sum', 'consolidation_credit:sum'])
        result['totals'] = {'debit': money(debit), 'credit': money(credit)}
        result['kpis'] = [
            {'key': 'lines', 'label': env._("Journal Items"), 'unit': 'number', 'value': result['count'], 'comparable': False},
            {'key': 'debit', 'label': env._("Debit"), 'unit': 'monetary', 'value': money(debit), 'comparable': False},
            {'key': 'credit', 'label': env._("Credit"), 'unit': 'monetary', 'value': money(credit), 'comparable': False},
        ]
        result['order'] = None
        result['notes'] = [env._(
            "Journal items by account, then date. Balance = running balance of the account, starting from its opening "
            "balance (balance sheet accounts: all earlier entries; income and expense accounts: since the start of the "
            "fiscal year). Lines and balances are in each company's currency.")] + self.state_note()
        return result


# ----------------------------------------------------------------------
# Partner balances: receivables and payables
# ----------------------------------------------------------------------
class PartnerLedger(AccountingMixin, BaseReport):
    """ Per partner on receivable or payable accounts: start, invoiced, credited, settled, end, overdue. """
    account_type = 'asset_receivable'
    invoice_type, refund_type = 'out_invoice', 'out_refund'
    partner_filter = 'partner_ids'
    filters = ('period', 'company', 'branch', 'customer')
    labels = {}

    @property
    def sign(self):
        return 1 if self.account_type == 'asset_receivable' else -1

    def base_domain(self):
        ctx = self.ctx
        return ([('account_id.account_type', '=', self.account_type), ('parent_state', '=', 'posted'),
                 ('partner_id', '!=', False)] + ctx.company_domain() + ctx.in_domain(self.partner_filter, 'partner_id'))

    def label(self, key):
        defaults = {'group': _lt("Partner"), 'opening': _lt("Balance at Start"), 'invoiced': _lt("Invoiced"),
                    'credited': _lt("Credit Notes"), 'settled': _lt("Paid"), 'closing': _lt("Balance at End"),
                    'overdue': _lt("Overdue Today")}
        return tr(self.env, self.labels.get(key, defaults[key]))

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        s = self.sign
        AML = self.aml_env(date_to=ctx.date_to)
        base = self.base_domain()
        rows = defaultdict(lambda: dict.fromkeys(('opening', 'invoiced', 'credited', 'settled', 'overdue'), 0.0))
        for partner, balance in AML._read_group(base + [('date', '<', ctx.date_from)], ['partner_id'], ['consolidation_balance:sum']):
            rows[partner]['opening'] = s * money(balance)
        period = base + self.dated(ctx.date_from, ctx.date_to)
        for partner, move_type, balance in AML._read_group(period, ['partner_id', 'move_id.move_type'], ['consolidation_balance:sum']):
            balance = money(balance)
            if move_type == self.invoice_type:
                rows[partner]['invoiced'] += s * balance
            elif move_type == self.refund_type:
                rows[partner]['credited'] -= s * balance
            else:  # payments, bank and miscellaneous entries
                rows[partner]['settled'] -= s * balance
        # open items past due, net of unused credit notes past due (as the aged balances)
        overdue_domain = base + [('reconciled', '=', False), ('date_maturity', '<', ctx.today)]
        for partner, residual in env['account.move.line']._read_group(overdue_domain, ['partner_id'], ['amount_residual:sum_currency']):
            if partner in rows or residual:
                rows[partner]['overdue'] = s * money(residual)
        result = []
        for partner, values in rows.items():
            values['closing'] = values['opening'] + values['invoiced'] - values['credited'] - values['settled']
            if not any(abs(v) > 0.000001 for v in values.values()):
                continue
            result.append({'id': partner.id, 'group': partner.display_name, **values,
                           '_drill': self.aml_drill(partner.display_name, base + [('partner_id', '=', partner.id),
                                                                               ('date', '<=', ctx.date_to)])})
        keys = ('opening', 'invoiced', 'credited', 'settled', 'closing', 'overdue')
        key, direction = 'closing', 'desc'
        if order and len(order.split()) == 2 and order.split()[0] in ('group',) + keys and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        result.sort(key=lambda r: r[key].lower() if key == 'group' else r[key], reverse=direction == 'desc')
        totals = {k: sum(r[k] for r in result) for k in keys}
        top = sorted(result, key=lambda r: -r['closing'])[:10]
        return {
            'kpis': [
                {'key': 'closing', 'label': self.label('closing'), 'unit': 'monetary', 'value': totals['closing'],
                 'comparable': False},
                {'key': 'invoiced', 'label': self.label('invoiced'), 'unit': 'monetary', 'value': totals['invoiced'],
                 'comparable': False},
                {'key': 'settled', 'label': self.label('settled'), 'unit': 'monetary', 'value': totals['settled'],
                 'comparable': False},
                {'key': 'overdue', 'label': self.label('overdue'), 'unit': 'monetary', 'value': totals['overdue'],
                 'comparable': False, 'higher_is_better': False},
            ],
            'charts': [{
                'key': 'closing', 'title': env._("%s (top 10)", self.label('closing')), 'subtitle': ctx.fmt_date(ctx.date_to),
                'type': 'hbar', 'unit': 'monetary', 'labels': [r['group'] for r in top],
                'datasets': [{'label': self.label('closing'), 'data': [r['closing'] for r in top], 'slot': 1}],
            }] if any(r['closing'] for r in top) else [],
            'columns': [column('group', self.label('group'), 'char', sortable='group')]
                       + [column(k, self.label(k), 'monetary', total=True, sortable=k) for k in keys],
            'rows': result[offset:offset + limit], 'totals': totals, 'count': len(result), 'order': f"{key} {direction}",
            'notes': [env._("Posted journal items on %(kind)s accounts by accounting date: balance at end = balance at "
                            "start + invoiced - credit notes - paid. \"Paid\" includes every other entry on these "
                            "accounts (payments, bank matching, write-offs). Overdue = open items past their due date "
                            "today, net of unused credit notes.", kind=env._("receivable") if s == 1 else env._("payable"))] + self.currency_note(),
        }


@register
class AccountsReceivable(PartnerLedger):
    key = 'accounting_accounts_receivable'
    title = _lt("Accounts Receivable")
    labels = {'group': _lt("Customer"), 'settled': _lt("Received")}


@register
class AccountsPayable(PartnerLedger):
    key = 'accounting_accounts_payable'
    title = _lt("Accounts Payable")
    account_type = 'liability_payable'
    invoice_type, refund_type = 'in_invoice', 'in_refund'
    partner_filter = 'supplier_ids'
    filters = ('period', 'company', 'branch', 'supplier')
    labels = {'group': _lt("Supplier"), 'invoiced': _lt("Billed")}


class OutstandingDocuments(AccountingMixin, DetailReport):
    """ Open customer invoices / vendor bills (current position). """
    model = 'account.move'
    snapshot = True
    move_types = ('out_invoice', 'out_refund')
    partner_filter = 'partner_ids'
    negate = ()
    default_order = 'invoice_date_due asc, id'
    currency_field = 'company_currency_id'
    fields_spec = (
        ('name', _lt("Document"), 'char', False),
        ('partner_id', _lt("Partner"), 'char', False),
        ('invoice_date', _lt("Date"), 'date', False),
        ('invoice_date_due', _lt("Due Date"), 'date', False),
        ('amount_total_signed', _lt("Total"), 'monetary', True),
        ('amount_residual_signed', _lt("Outstanding"), 'monetary', True),
    )

    def domain(self, previous=False):
        ctx = self.ctx
        return ([('move_type', 'in', self.move_types), ('state', '=', 'posted'), ('amount_residual', '!=', 0)]
                + ctx.company_domain() + ctx.in_domain('journal_ids', 'journal_id')
                + ctx.in_domain(self.partner_filter, 'commercial_partner_id'))

    def total_aggregate(self, key):
        return 'sum'  # converted per company below

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['id'],
                'views': [[False, 'form']], 'target': 'current'}

    def converted(self, domain, field):
        value = sum_by_company(self.ctx, 'account.move', domain, [], f'{field}:sum').get((), 0.0)
        return -value if field in self.negate else value

    def kpis(self):
        env, ctx = self.env, self.ctx
        domain = self.domain()
        overdue = domain + [('invoice_date_due', '<', ctx.today)]
        [(count,)] = env['account.move']._read_group(domain, [], ['__count'])
        return [
            {'key': 'outstanding', 'label': env._("Outstanding"), 'unit': 'monetary',
             'value': self.converted(domain, 'amount_residual_signed'), 'comparable': False},
            {'key': 'overdue', 'label': env._("Overdue"), 'unit': 'monetary',
             'value': self.converted(overdue, 'amount_residual_signed'), 'comparable': False, 'higher_is_better': False},
            {'key': 'documents', 'label': env._("Open Documents"), 'unit': 'number', 'value': count, 'comparable': False},
        ]

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env, ctx = self.env, self.ctx
        for row in result['rows']:
            due = fields.Date.to_date(row['invoice_date_due']) if row.get('invoice_date_due') else None
            row['days_overdue'] = (ctx.today - due).days if due and due < ctx.today else 0
            if (row.get('amount_residual_signed') or 0.0) < 0:
                row['status'] = env._("Credit to use")
                row['days_overdue'] = 0
            else:
                row['status'] = env._("Overdue") if row['days_overdue'] else env._("Not due")
        result['columns'] += [column('days_overdue', env._("Days Overdue"), 'integer'), column('status', env._("Status"), 'char')]
        result['totals'] = {f: self.converted(self.domain(), f) for f in ('amount_total_signed', 'amount_residual_signed')}
        result['notes'] = [env._("Posted documents with an amount still to be paid, today. Credit notes not used yet "
                                 "reduce the outstanding amount.")] + self.currency_note()
        return result


@register
class CustomerOutstanding(OutstandingDocuments):
    key = 'accounting_customer_outstanding_report'
    title = _lt("Customer Outstanding Report")
    filters = ('company', 'branch', 'journal', 'customer')


@register
class SupplierOutstanding(OutstandingDocuments):
    key = 'accounting_supplier_outstanding_report'
    title = _lt("Supplier Outstanding Report")
    filters = ('company', 'branch', 'journal', 'supplier')
    move_types = ('in_invoice', 'in_refund')
    partner_filter = 'supplier_ids'
    negate = ('amount_total_signed', 'amount_residual_signed')  # owed to suppliers, shown positive


# ----------------------------------------------------------------------
# Aged balances
# ----------------------------------------------------------------------
AGED_BUCKETS = (('current', None, 0), ('b1', 1, 30), ('b2', 31, 60), ('b3', 61, 90), ('b4', 91, 120), ('older', 121, None))


class AgedBalance(AccountingMixin, BaseReport):
    account_type = 'asset_receivable'
    partner_filter = 'partner_ids'
    filters = ('period', 'company', 'branch', 'customer')
    snapshot = True

    def snapshot_label(self):
        return self.env._("Aged as of %s (end of the selected period), by due date", self.ctx.fmt_date(self.ctx.date_to))

    def bucket_labels(self):
        env = self.env
        return {'current': env._("Not Due"), 'b1': env._("1–30 Days"), 'b2': env._("31–60 Days"),
                'b3': env._("61–90 Days"), 'b4': env._("91–120 Days"), 'older': env._("Older")}

    def open_items(self, as_of):
        """ [(line dict, residual at ``as_of`` in company currency)] using reconciliations dated up to ``as_of``. """
        ctx, env = self.ctx, self.env
        AML = env['account.move.line']
        domain = ([('account_id.account_type', '=', self.account_type), ('parent_state', '=', 'posted'),
                   ('date', '<=', as_of)] + ctx.company_domain() + ctx.in_domain(self.partner_filter, 'partner_id')
                  + ['|', ('reconciled', '=', False), '|', ('matched_debit_ids.max_date', '>', as_of),
                     ('matched_credit_ids.max_date', '>', as_of)])
        lines = AML.search_read(domain, ['partner_id', 'balance', 'date', 'date_maturity', 'company_id', 'move_name'])
        ids = [l['id'] for l in lines]
        settled = defaultdict(float)
        for partial in env['account.partial.reconcile'].search_read(
                [('max_date', '<=', as_of), '|', ('debit_move_id', 'in', ids), ('credit_move_id', 'in', ids)],
                ['debit_move_id', 'credit_move_id', 'amount']):
            settled[partial['debit_move_id'][0]] -= partial['amount']
            settled[partial['credit_move_id'][0]] += partial['amount']
        return [(l, l['balance'] + settled[l['id']]) for l in lines]

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        as_of = ctx.date_to
        s = 1 if self.account_type == 'asset_receivable' else -1
        companies = {c.id: c for c in ctx.companies}
        rows = defaultdict(lambda: dict.fromkeys([b[0] for b in AGED_BUCKETS], 0.0))
        names = {}
        for item, residual in self.open_items(as_of):
            company = companies.get(item['company_id'][0])
            if company is None or company.currency_id.is_zero(residual):
                continue
            due = item['date_maturity'] or item['date']
            days = (as_of - due).days
            bucket = next(key for key, low, high in AGED_BUCKETS
                          if (low is None or days >= low) and (high is None or days <= high))
            partner_id = item['partner_id'][0] if item['partner_id'] else False
            names[partner_id] = item['partner_id'][1] if item['partner_id'] else env._("Unknown partner")
            rows[partner_id][bucket] += s * ctx.to_currency(residual, company)
        keys = [b[0] for b in AGED_BUCKETS]
        result = []
        for partner_id, values in rows.items():
            values['total'] = sum(values[k] for k in keys)
            values['overdue'] = values['total'] - values['current']
            result.append({'id': partner_id or 0, 'group': names[partner_id], **values,
                           '_drill': self.aml_drill(names[partner_id], [
                               ('account_id.account_type', '=', self.account_type), ('parent_state', '=', 'posted'),
                               ('partner_id', '=', partner_id), ('reconciled', '=', False)] + ctx.company_domain())})
        sort_keys = ['group', 'total', 'overdue'] + keys
        key, direction = 'total', 'desc'
        if order and len(order.split()) == 2 and order.split()[0] in sort_keys and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        result.sort(key=lambda r: r[key].lower() if key == 'group' else r[key], reverse=direction == 'desc')
        totals = {k: sum(r[k] for r in result) for k in keys + ['total', 'overdue']}
        labels = self.bucket_labels()
        return {
            'kpis': [
                {'key': 'total', 'label': env._("Total Outstanding"), 'unit': 'monetary', 'value': totals['total'], 'comparable': False},
                {'key': 'overdue', 'label': env._("Overdue"), 'unit': 'monetary', 'value': totals['overdue'],
                 'comparable': False, 'higher_is_better': False},
                {'key': 'old', 'label': env._("Over 90 Days"), 'unit': 'monetary', 'value': totals['b4'] + totals['older'],
                 'comparable': False, 'higher_is_better': False},
                {'key': 'overdue_share', 'label': env._("Share Overdue"), 'unit': 'percent',
                 'value': ratio(totals['overdue'], totals['total'], 100.0), 'comparable': False, 'higher_is_better': False},
            ],
            'charts': [{
                'key': 'aging', 'title': env._("Outstanding by age"), 'subtitle': ctx.fmt_date(as_of),
                'type': 'bar', 'unit': 'monetary', 'labels': [labels[k] for k in keys],
                'datasets': [{'label': env._("Outstanding"), 'data': [totals[k] for k in keys], 'slot': 1}],
            }] if result else [],
            'columns': [column('group', env._("Partner"), 'char', sortable='group')]
                       + [column(k, labels[k], 'monetary', total=True, sortable=k) for k in keys]
                       + [column('total', env._("Total"), 'monetary', total=True, sortable='total')],
            'rows': result[offset:offset + limit], 'totals': totals, 'count': len(result), 'order': f"{key} {direction}",
            'notes': [env._("Open items on %(kind)s accounts at the date, after the payments and credit notes matched "
                            "with them up to that date. Age = days past the due date.",
                            kind=env._("receivable") if s == 1 else env._("payable"))] + self.currency_note(),
        }


@register
class AgedReceivables(AgedBalance):
    key = 'accounting_aged_receivables'
    title = _lt("Aged Receivables")


@register
class AgedPayables(AgedBalance):
    key = 'accounting_aged_payables'
    title = _lt("Aged Payables")
    account_type = 'liability_payable'
    partner_filter = 'supplier_ids'
    filters = ('period', 'company', 'branch', 'supplier')


# ----------------------------------------------------------------------
# Income and expense analysis
# ----------------------------------------------------------------------
PL_DIMENSIONS = {
    'account': ('account_id', _lt("Account")),
    'partner': ('partner_id', _lt("Partner")),
    'journal': ('journal_id', _lt("Journal")),
    'branch': ('company_id', _lt("Company / Branch")),
    'month': ('date:month', _lt("Month")),
}


class PLAnalysis(AccountingMixin, GroupedReport):
    model = 'account.move.line'
    account_types = EXPENSE_TYPES
    sign = 1
    filters = ('period', 'company', 'branch', 'journal', 'dimension', 'account', 'customer', 'move_state')
    filter_labels = {'dimension': _lt("Group by"), 'customer': _lt("Partner")}
    compare = share = True
    sort_key = 'amount'
    empty_label = _lt("None")
    drill_views = ('list', 'pivot')

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [[k, tr(env, v[1])] for k, v in PL_DIMENSIONS.items()]
        return super().selection_options(env, name)

    @property
    def dimension(self):
        value = self.ctx.raw.get('dimension')
        return value if value in PL_DIMENSIONS else 'account'

    @property
    def chronological(self):
        return self.dimension == 'month'

    def get_groupby(self):
        return PL_DIMENSIONS[self.dimension][0]

    def get_group_label(self):
        return tr(self.env, PL_DIMENSIONS[self.dimension][1])

    def domain(self, previous=False):
        ctx = self.ctx
        start, end = (ctx.prev_from, ctx.prev_to) if previous else (ctx.date_from, ctx.date_to)
        return (self.aml_domain() + self.types(self.account_types) + self.dated(start, end)
                + ctx.in_domain('account_ids', 'account_id') + ctx.in_domain('partner_ids', 'partner_id'))

    def read_group(self, domain, groupby, aggregates, **kwargs):
        return self.aml_env(self.ctx.date_from, self.ctx.date_to)._read_group(domain, groupby, aggregates, **kwargs)

    def format_group(self, value):
        if self.dimension == 'account' and hasattr(value, '_name') and value:
            return value.id, self.account_label(value)
        return super().format_group(value)

    def get_measures(self):
        return [
            M('amount', _lt("Amount"), 'consolidation_balance:sum', kpi=True, sign=self.sign,
              higher_is_better=self.sign == -1),
            M('entries', _lt("Entries"), 'move_id:count_distinct', 'integer', total=False),
            M('lines', _lt("Journal Items"), '__count', 'integer'),
        ]

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] += self.currency_note() + self.state_note()
        return result


@register
class ExpenseReport(PLAnalysis):
    key = 'accounting_expense_report'
    title = _lt("Expense Report")
    notes = (_lt("Posted journal items on expense accounts (expenses, cost of revenue, depreciation) by accounting "
                 "date; vendor credit notes reduce them."),)


@register
class IncomeReport(PLAnalysis):
    key = 'accounting_income_report'
    title = _lt("Income Report")
    account_types = INCOME_TYPES
    sign = -1
    notes = (_lt("Posted journal items on income accounts (revenue and other income) by accounting date; customer "
                 "credit notes reduce them. This is accounting income (invoices and POS sessions), not sales orders."),)


# ----------------------------------------------------------------------
# Tax
# ----------------------------------------------------------------------
@register
class TaxReport(AccountingMixin, BaseReport):
    key = 'accounting_tax_report'
    title = _lt("Tax Report")
    filters = ('period', 'company', 'branch', 'journal', 'move_state')

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        base_domain = self.aml_domain() + self.dated(ctx.date_from, ctx.date_to)
        AML = self.aml_env(ctx.date_from, ctx.date_to)
        tax_amounts = dict(AML._read_group(base_domain + [('tax_line_id', '!=', False)], ['tax_line_id'], ['consolidation_balance:sum']))
        bases = dict(AML._read_group(base_domain + [('tax_ids', '!=', False)], ['tax_ids'], ['consolidation_balance:sum']))
        taxes = env['account.tax'].with_context(active_test=False).browse({t.id for t in (*tax_amounts, *bases)})
        rows, totals = [], {}
        for use, label in (('sale', env._("Sales taxes (collected)")), ('purchase', env._("Purchase taxes (deductible)")),
                           ('none', env._("Other taxes"))):
            group = taxes.filtered(lambda t: t.type_tax_use == use).sorted(lambda t: (t.sequence, t.name))
            if not group:
                totals[use] = 0.0
                continue
            sign = -1 if use == 'sale' else 1
            rows.append(line(f"h_{use}", label, style='section'))
            tax_total = base_total = 0.0
            for tax in group:
                base = sign * money(bases.get(tax))
                amount = sign * money(tax_amounts.get(tax))
                tax_total += amount
                base_total += base
                rows.append(line(f"t_{tax.id}", tax.display_name, level=1, base=base, current=amount,
                                 rate=tax.amount if tax.amount_type == 'percent' else None,
                                 drill=self.aml_drill(tax.display_name, base_domain + ['|', ('tax_line_id', '=', tax.id),
                                                                                       ('tax_ids', 'in', tax.id)])))
            rows.append(line(f"s_{use}", env._("Total"), base=base_total, current=tax_total, style='subtotal'))
            totals[use] = tax_total
        net = totals.get('sale', 0.0) - totals.get('purchase', 0.0) + totals.get('none', 0.0)
        rows.append(line('net', env._("Net tax payable (collected − deductible)"), current=net, style='total'))
        return self.statement_payload(rows, [
            column('group', env._("Tax"), 'char'),
            column('rate', env._("Rate %"), 'float'),
            column('base', env._("Base Amount"), 'monetary'),
            column('current', env._("Tax Amount"), 'monetary'),
        ], [
            {'key': 'collected', 'label': env._("Tax Collected"), 'unit': 'monetary', 'value': totals.get('sale', 0.0), 'comparable': False},
            {'key': 'deductible', 'label': env._("Tax Deductible"), 'unit': 'monetary', 'value': totals.get('purchase', 0.0), 'comparable': False},
            {'key': 'net', 'label': env._("Net Tax Payable"), 'unit': 'monetary', 'value': net, 'comparable': False},
        ], [], [env._("Generic tax report: tax amounts from tax journal items, base amounts from the journal items "
                      "carrying each tax, by accounting date; credit notes reduce both. Country-specific tax return "
                      "grids are not part of Odoo Community.")])


# ----------------------------------------------------------------------
# Bank / cash transactions and journal entries
# ----------------------------------------------------------------------
class LiquidityTransactions(AccountingMixin, DetailReport):
    model = 'account.bank.statement.line'
    journal_type = 'bank'
    filters = ('period', 'company', 'branch', 'journal', 'customer')
    filter_labels = {'customer': _lt("Partner")}
    default_order = 'internal_index desc'
    currency_field = 'currency_id'
    fields_spec = (
        ('date', _lt("Date"), 'date', False),
        ('journal_id', _lt("Journal"), 'char', False),
        ('payment_ref', _lt("Label"), 'char', False),
        ('partner_id', _lt("Partner"), 'char', False),
        ('amount', _lt("Amount"), 'monetary', True),
    )
    extra_fields = ('is_reconciled', 'move_id')

    def domain(self, previous=False):
        ctx = self.ctx
        return ([('journal_id.type', '=', self.journal_type), ('move_id.state', '!=', 'cancel')]
                + ctx.company_domain() + ctx.in_domain('journal_ids', 'journal_id')
                + ctx.in_domain('partner_ids', 'partner_id')
                + ctx.date_domain('date', is_datetime=False, previous=previous))

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['move_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('move_id') else None

    def kpis(self):
        env = self.env
        Line = env[self.model]
        domain = self.domain()
        [(money_in,)] = Line._read_group(domain + [('amount', '>', 0)], [], ['amount:sum_currency'])
        [(money_out,)] = Line._read_group(domain + [('amount', '<', 0)], [], ['amount:sum_currency'])
        [(open_count,)] = Line._read_group(domain + [('is_reconciled', '=', False)], [], ['__count'])
        # full balance of the journals' bank/cash accounts (all entries on them, not only statement lines)
        ctx = self.ctx
        journals = env['account.journal'].search([('type', '=', self.journal_type)] + ctx.company_domain()
                                                 + ctx.in_domain('journal_ids', 'id'))
        balance = self.total([('parent_state', '=', 'posted'), ('account_id', 'in', journals.default_account_id.ids)]
                             + ctx.company_domain() + self.dated(date_to=ctx.date_to), translation='current')
        return [
            {'key': 'in', 'label': env._("Money In"), 'unit': 'monetary', 'value': money(money_in), 'comparable': False},
            {'key': 'out', 'label': env._("Money Out"), 'unit': 'monetary', 'value': -money(money_out), 'comparable': False},
            {'key': 'net', 'label': env._("Net"), 'unit': 'monetary', 'value': money(money_in) + money(money_out), 'comparable': False},
            {'key': 'balance', 'label': env._("Account Balance at End"), 'unit': 'monetary', 'value': balance, 'comparable': False},
            {'key': 'unmatched', 'label': env._("Not Reconciled"), 'unit': 'number', 'value': open_count,
             'comparable': False, 'higher_is_better': False},
        ]

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env = self.env
        lines = {l['id']: l for l in env[self.model].browse([r['id'] for r in result['rows']]).read(['is_reconciled'])}
        for row in result['rows']:
            row['reconciled'] = env._("Yes") if lines.get(row['id'], {}).get('is_reconciled') else env._("No")
        result['columns'].append(column('reconciled', env._("Reconciled"), 'char'))
        result['notes'] = [env._("Statement lines of %s journals by date, in the journal's currency. Account balance = "
                                 "posted balance of the journals' bank and cash accounts at the end of the period.",
                                 self.journal_type)] + self.currency_note()
        return result


@register
class BankTransactions(LiquidityTransactions):
    key = 'accounting_bank_transactions'
    title = _lt("Bank Transactions")


@register
class CashTransactions(LiquidityTransactions):
    key = 'accounting_cash_transactions'
    title = _lt("Cash Transactions")
    journal_type = 'cash'


@register
class JournalEntries(AccountingMixin, DetailReport):
    key = 'accounting_journal_entries'
    title = _lt("Journal Entries")
    model = 'account.move'
    filters = ('period', 'company', 'branch', 'journal', 'customer', 'move_state')
    filter_labels = {'customer': _lt("Partner")}
    default_order = 'date desc, name desc, id desc'
    currency_field = 'company_currency_id'
    fields_spec = (
        ('date', _lt("Date"), 'date', False),
        ('name', _lt("Number"), 'char', False),
        ('journal_id', _lt("Journal"), 'char', False),
        ('partner_id', _lt("Partner"), 'char', False),
        ('ref', _lt("Reference"), 'char', False),
        ('move_type', _lt("Type"), 'char', False),
        ('amount_total_signed', _lt("Amount"), 'monetary', False),
        ('state', _lt("Status"), 'char', False),
    )

    def domain(self, previous=False):
        ctx = self.ctx
        return ([('state', 'in', self.states)] + ctx.company_domain() + ctx.in_domain('journal_ids', 'journal_id')
                + ctx.in_domain('partner_ids', 'partner_id') + ctx.date_domain('date', is_datetime=False, previous=previous))

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['id'],
                'views': [[False, 'form']], 'target': 'current'}

    def kpis(self):
        env = self.env
        Move = env['account.move']
        [(count,)] = Move._read_group(self.domain(), [], ['__count'])
        [(prev,)] = Move._read_group(self.domain(previous=True), [], ['__count'])
        states = dict(Move._read_group(self.domain(), ['state'], ['__count']))
        kpis = [{'key': 'entries', 'label': env._("Entries"), 'unit': 'number', 'value': count, 'previous': prev,
                 'growth': growth(count, prev), 'comparable': True}]
        if 'draft' in self.states:
            kpis.append({'key': 'draft', 'label': env._("Draft"), 'unit': 'number', 'value': states.get('draft', 0),
                         'comparable': False, 'higher_is_better': False})
        return kpis

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        Move = self.env['account.move']
        types = dict(Move._fields['move_type']._description_selection(self.env))
        states = dict(Move._fields['state']._description_selection(self.env))
        for row in result['rows']:
            row['move_type'] = types.get(row['move_type'], row['move_type'])
            row['state'] = states.get(row['state'], row['state'])
        result['notes'] = [self.env._("Journal entries by accounting date. Amount = total of the entry in the company "
                                      "currency (negative for vendor bills and customer credit notes).")] + self.state_note()
        return result
