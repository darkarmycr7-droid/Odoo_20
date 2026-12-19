""" Point of Sale reports.

Sources:
* report.pos.order - Odoo's POS "Orders Analysis" (one row per order line);
  amounts in company currency, totals converted with 'sum_currency'.
* pos.payment      - payments; the amount is net of change given back
  (change is stored as a negative 'is_change' payment).
* pos.session + its cash statement - opening, counted and expected cash.
  Each statement line of a session is classified by its counterpart account:
  journal profit/loss account = counting difference, journal suspense account
  = manual cash in/out, anything else = cash taken on orders.

Orders in draft or cancelled are excluded; refunds are included (negative).
"""
from collections import defaultdict

from odoo.exceptions import AccessError
from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio
from .period import tr
from .registry import growth, register

_lt = LazyTranslate(__name__)

POS_EXCLUDED_STATES = ('draft', 'cancel')


def cashier_field(env, model):
    """ pos_hr records the employee who served the order; otherwise the user. """
    return 'employee_id' if 'employee_id' in env[model]._fields else 'user_id'


class PosReportMixin:
    model = 'report.pos.order'
    required_models = ('report.pos.order',)
    filters = ('period', 'company', 'branch', 'pos_config', 'cashier', 'customer', 'product', 'category')
    date_field = 'date'

    @classmethod
    def filter_descriptors(cls, env):
        specs = super().filter_descriptors(env)
        for spec in specs:
            if spec['name'] == 'cashier' and cashier_field(env, 'pos.order') == 'employee_id':
                spec.update(model='hr.employee', field='employee_ids', domain=[])
        return specs

    @property
    def cashier_ids(self):
        if cashier_field(self.env, 'pos.order') == 'employee_id':
            return self.ctx.ids('employee_ids')
        return self.ctx.ids('cashier_ids')

    def order_prefix(self):
        """ Path from the report model to pos.order fields ('' when the model is pos.order). """
        return ''

    def domain(self, previous=False):
        ctx, p = self.ctx, self.order_prefix()
        domain = [(f'{p}state', 'not in', POS_EXCLUDED_STATES)] + ctx.company_domain()
        domain += ctx.date_domain(self.date_field, previous=previous)
        domain += ctx.in_domain('pos_config_ids', f'{p}config_id')
        if self.cashier_ids:
            domain.append((f'{p}{cashier_field(self.env, "pos.order")}', 'in', self.cashier_ids))
        domain += ctx.in_domain('partner_ids', 'partner_id')
        if self.model == 'report.pos.order':
            domain += ctx.in_domain('product_ids', 'product_id') + ctx.in_domain('categ_ids', 'product_categ_id')
        return domain


def pos_measures(kpis=('untaxed', 'total', 'orders')):
    return [
        M('orders', _lt("Orders"), 'order_id:count_distinct', 'integer', kpi='orders' in kpis),
        M('qty', _lt("Quantity"), 'product_qty:sum', 'float'),
        M('discount', _lt("Discount"), 'total_discount:sum_currency', kpi='discount' in kpis, higher_is_better=False),
        M('untaxed', _lt("Untaxed"), 'price_subtotal_excl:sum_currency', kpi='untaxed' in kpis),
        M('tax', _lt("Tax"), derive=lambda v: (v.get('total') or 0.0) - (v.get('untaxed') or 0.0)),
        M('total', _lt("Total"), 'price_total:sum_currency', kpi='total' in kpis),
        M('margin', _lt("Margin"), 'margin:sum_currency', kpi='margin' in kpis),
        M('aov', _lt("Avg. Ticket"), derive=lambda v: ratio(v.get('total'), v.get('orders'))),
    ]


class GroupedPos(PosReportMixin, GroupedReport):
    sort_key = 'total'

    def get_measures(self):
        return pos_measures()


# ----------------------------------------------------------------------
# By time
# ----------------------------------------------------------------------
class PeriodPos(GroupedPos):
    chronological = True
    group_label = _lt("Period")
    notes = (_lt("Refunds are included as negative amounts. Orders = distinct POS orders."),)

    def get_measures(self):
        return pos_measures(kpis=('untaxed', 'total', 'orders', 'discount', 'margin'))


@register
class DailyPos(PeriodPos):
    key = 'pos_daily_pos_sales'
    title = _lt("Daily POS Sales")
    groupby = 'date:day'


@register
class MonthlyPos(PeriodPos):
    key = 'pos_monthly_pos_sales'
    title = _lt("Monthly POS Sales")
    groupby = 'date:month'


@register
class HourlyPos(PeriodPos):
    key = 'pos_hourly_sales_report'
    title = _lt("Hourly Sales Report")
    groupby = 'date:hour_number'
    group_label = _lt("Hour")
    notes = (_lt("Hours are in your time zone. Each hour adds up every day of the period."),)


# ----------------------------------------------------------------------
# By dimension
# ----------------------------------------------------------------------
@register
class CashierPos(GroupedPos):
    key = 'pos_cashier_wise_sales'
    title = _lt("Cashier-wise Sales")
    group_label = _lt("Cashier")
    empty_label = _lt("Unknown cashier")
    compare = share = True

    def get_groupby(self):
        return cashier_field(self.env, self.model)


@register
class ProductPos(GroupedPos):
    key = 'pos_product_wise_pos_sales'
    title = _lt("Product-wise POS Sales")
    groupby = 'product_id'
    group_label = _lt("Product")
    compare = share = True


@register
class CustomerPos(GroupedPos):
    key = 'pos_customer_wise_pos_sales'
    title = _lt("Customer-wise POS Sales")
    groupby = 'partner_id'
    group_label = _lt("Customer")
    empty_label = _lt("Walk-in customer")
    compare = share = True


@register
class BranchPos(GroupedPos):
    key = 'pos_branch_wise_pos_performance'
    title = _lt("Branch-wise POS Performance")
    filters = ('period', 'company', 'branch', 'dimension', 'pos_config', 'cashier')
    filter_labels = {'dimension': _lt("Compare")}
    compare = share = True

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [['branch', env._("Companies / branches")], ['shop', env._("Points of sale")]]
        return []

    def get_groupby(self):
        return 'config_id' if self.ctx.raw.get('dimension') == 'shop' else 'company_id'

    def get_group_label(self):
        return self.env._("Point of Sale") if self.get_groupby() == 'config_id' else self.env._("Company / Branch")

    def get_measures(self):
        measures = pos_measures()
        measures.insert(1, M('sessions', _lt("Sessions"), 'session_id:count_distinct', 'integer', total=False))
        return measures


# ----------------------------------------------------------------------
# Payments
# ----------------------------------------------------------------------
class PaymentMixin(PosReportMixin):
    model = 'pos.payment'
    required_models = ('pos.payment',)
    date_field = 'payment_date'
    filters = ('period', 'company', 'branch', 'pos_config', 'cashier', 'customer', 'payment_method')

    def order_prefix(self):
        return 'pos_order_id.'

    def domain(self, previous=False):
        return super().domain(previous) + self.ctx.in_domain('payment_method_ids', 'payment_method_id')


@register
class PaymentMethodPos(PaymentMixin, GroupedReport):
    key = 'pos_payment_method_report'
    title = _lt("Payment Method Report")
    groupby = 'payment_method_id'
    group_label = _lt("Payment Method")
    sort_key = 'amount'
    compare = share = True
    notes = (_lt("Amounts are net of change given back to customers; refunds paid out are negative."),)

    def get_measures(self):
        return [
            M('payments', _lt("Payments"), '__count', 'integer', kpi=True),
            M('amount', _lt("Amount"), 'amount:sum_currency', kpi=True),
            M('average', _lt("Average Payment"), derive=lambda v: ratio(v.get('amount'), v.get('payments'))),
        ]


@register
class CashCollection(PaymentMixin, GroupedReport):
    key = 'pos_cash_collection_report'
    title = _lt("Cash Collection Report")
    group_label = _lt("Session")
    filters = ('period', 'company', 'branch', 'pos_config', 'cashier')
    notes = (_lt("Cash payment methods only. Net cash = cash received - change given - refunds paid out."),)

    def domain(self, previous=False):
        return super().domain(previous) + [('payment_method_id.type', '=', 'cash')]

    def compute(self, offset, limit, order):
        env = self.env
        Payment = env['pos.payment']
        parts = {
            'received': [('is_change', '=', False), ('amount', '>', 0)],
            'change': [('is_change', '=', True)],
            'refunds': [('is_change', '=', False), ('amount', '<', 0)],
        }
        by_session = defaultdict(lambda: {'received': 0.0, 'change': 0.0, 'refunds': 0.0, 'payments': 0})
        for key, extra in parts.items():
            for session, amount, count in Payment._read_group(self.domain() + extra, ['session_id'],
                                                              ['amount:sum_currency', '__count']):
                by_session[session][key] += amount or 0.0
                by_session[session]['payments'] += count
        sessions = sorted(by_session, key=lambda s: s.start_at or s.create_date, reverse=True)
        rows = []
        for session in sessions[offset:offset + limit]:
            values = by_session[session]
            rows.append({
                'id': session.id, 'group': session.display_name, 'shop': session.config_id.display_name,
                'opened_by': session.user_id.display_name, 'start': session.start_at,
                'payments': values['payments'], 'received': values['received'],
                'change': -values['change'], 'refunds': -values['refunds'],
                'net': values['received'] + values['change'] + values['refunds'],
                '_drill': self.act_window(session.display_name, 'pos.payment',
                                          self.domain() + [('session_id', '=', session.id)]),
            })
        totals = {k: sum(v[k] for v in by_session.values()) for k in ('received', 'change', 'refunds', 'payments')}
        net = totals['received'] + totals['change'] + totals['refunds']
        [(prev_net,)] = Payment._read_group(self.domain(previous=True), [], ['amount:sum_currency'])
        return {
            'kpis': [
                {'key': 'net', 'label': env._("Net Cash Collected"), 'unit': 'monetary', 'value': net,
                 'previous': prev_net or 0.0, 'growth': growth(net, prev_net or 0.0), 'comparable': True},
                {'key': 'received', 'label': env._("Cash Received"), 'unit': 'monetary',
                 'value': totals['received'], 'comparable': False},
                {'key': 'change', 'label': env._("Change Given"), 'unit': 'monetary',
                 'value': -totals['change'], 'comparable': False},
                {'key': 'refunds', 'label': env._("Refunds Paid Out"), 'unit': 'monetary',
                 'value': -totals['refunds'], 'comparable': False, 'higher_is_better': False},
            ],
            'charts': [],
            'columns': [
                column('group', env._("Session"), 'char'),
                column('shop', env._("Point of Sale"), 'char'),
                column('opened_by', env._("Opened by"), 'char'),
                column('start', env._("Opened"), 'datetime'),
                column('payments', env._("Payments"), 'integer', total=True),
                column('received', env._("Cash Received"), 'monetary', total=True),
                column('change', env._("Change Given"), 'monetary', total=True),
                column('refunds', env._("Refunds Paid Out"), 'monetary', total=True),
                column('net', env._("Net Cash"), 'monetary', total=True),
            ],
            'rows': rows,
            'totals': {'payments': totals['payments'], 'received': totals['received'], 'change': -totals['change'],
                       'refunds': -totals['refunds'], 'net': net},
            'count': len(sessions),
            'notes': [tr(env, n) for n in self.notes],
        }


# ----------------------------------------------------------------------
# Sessions
# ----------------------------------------------------------------------
class SessionMixin(PosReportMixin):
    model = 'pos.session'
    required_models = ('pos.session', 'report.pos.order', 'pos.payment')
    filters = ('period', 'company', 'branch', 'pos_config')
    date_field = 'start_at'
    closed_only = False

    def session_domain(self, previous=False):
        ctx = self.ctx
        domain = ctx.company_domain() + ctx.date_domain(self.date_field, previous=previous)
        domain += ctx.in_domain('pos_config_ids', 'config_id')
        if self.closed_only:
            domain.append(('state', '=', 'closed'))
        return domain

    def payments_by_session(self, session_ids):
        """ {session_id: {method: amount}} and the cash method types. """
        result = defaultdict(dict)
        for session, method, amount in self.env['pos.payment']._read_group(
                [('session_id', 'in', session_ids), ('pos_order_id.state', 'not in', POS_EXCLUDED_STATES)],
                ['session_id', 'payment_method_id'], ['amount:sum_currency']):
            result[session.id][method] = amount or 0.0
        return result

    def cash_statement(self, sessions):
        """ {session_id: dict(opening, orders, inout, difference, counted)} from the cash statements.
        Raises AccessError when the user cannot read accounting entries. """
        Line = self.env['account.bank.statement.line']
        lines = Line.search_read([('pos_session_id', 'in', sessions.ids)],
                                 ['pos_session_id', 'amount', 'move_id', 'journal_id'])
        journals = self.env['account.journal'].browse({l['journal_id'][0] for l in lines if l['journal_id']})
        diff_accounts = set((journals.profit_account_id | journals.loss_account_id).ids)
        inout_accounts = set(journals.suspense_account_id.ids)
        move_ids = [l['move_id'][0] for l in lines if l['move_id']]
        kind_by_move = {}
        for aml in self.env['account.move.line'].search_read(
                [('move_id', 'in', move_ids), ('account_id', 'in', list(diff_accounts | inout_accounts))],
                ['move_id', 'account_id']):
            kind_by_move[aml['move_id'][0]] = 'difference' if aml['account_id'][0] in diff_accounts else 'inout'
        result = {s.id: {'opening': s.opening_balance or 0.0, 'orders': 0.0, 'inout': 0.0, 'difference': 0.0}
                  for s in sessions}
        for line in lines:
            kind = kind_by_move.get(line['move_id'][0] if line['move_id'] else None, 'orders')
            result[line['pos_session_id'][0]][kind] += line['amount'] or 0.0
        for values in result.values():
            values['expected'] = values['opening'] + values['orders'] + values['inout']
            values['counted'] = values['expected'] + values['difference']
        return result


@register
class SessionSummary(SessionMixin, DetailReport):
    key = 'pos_pos_session_summary'
    title = _lt("POS Session Summary")
    default_order = 'start_at desc, id desc'
    fields_spec = (
        ('name', _lt("Session"), 'char', False),
        ('config_id', _lt("Point of Sale"), 'char', False),
        ('user_id', _lt("Opened by"), 'char', False),
        ('start_at', _lt("Opened"), 'datetime', False),
        ('stop_at', _lt("Closed"), 'datetime', False),
        ('state', _lt("Status"), 'char', False),
    )
    notes = (_lt("Sessions opened in the period. Sales figures exclude draft and cancelled orders; refunds are negative."),)

    def domain(self, previous=False):
        return self.session_domain(previous)

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env = self.env
        ids = [row['id'] for row in result['rows']]
        sales = {s.id: (orders, untaxed, total) for s, orders, untaxed, total in env['report.pos.order']._read_group(
            [('session_id', 'in', ids), ('state', 'not in', POS_EXCLUDED_STATES)], ['session_id'],
            ['order_id:count_distinct', 'price_subtotal_excl:sum_currency', 'price_total:sum_currency'])}
        refunds = {s.id: total for s, total in env['report.pos.order']._read_group(
            [('session_id', 'in', ids), ('state', 'not in', POS_EXCLUDED_STATES), ('order_id.is_refund', '=', True)],
            ['session_id'], ['price_total:sum_currency'])}
        payments = self.payments_by_session(ids)
        state_labels = dict(env['pos.session']._fields['state']._description_selection(env))
        for row in result['rows']:
            orders, untaxed, total = sales.get(row['id'], (0, 0.0, 0.0))
            row.update(orders=orders, untaxed=untaxed or 0.0, total=total or 0.0,
                       refunds=-(refunds.get(row['id']) or 0.0),
                       payments='; '.join(f"{m.display_name}: {a:,.2f}" for m, a in payments.get(row['id'], {}).items()),
                       state=state_labels.get(row['state'], row['state']))
        all_ids = env['pos.session'].search(self.domain()).ids
        [(orders, untaxed, total)] = env['report.pos.order']._read_group(
            [('session_id', 'in', all_ids), ('state', 'not in', POS_EXCLUDED_STATES)], [],
            ['order_id:count_distinct', 'price_subtotal_excl:sum_currency', 'price_total:sum_currency'])
        [(refunded,)] = env['report.pos.order']._read_group(
            [('session_id', 'in', all_ids), ('state', 'not in', POS_EXCLUDED_STATES), ('order_id.is_refund', '=', True)],
            [], ['price_total:sum_currency'])
        result['columns'] += [
            column('orders', env._("Orders"), 'integer', total=True),
            column('untaxed', env._("Untaxed"), 'monetary', total=True),
            column('total', env._("Total"), 'monetary', total=True),
            column('refunds', env._("Refunds"), 'monetary', total=True),
            column('payments', env._("Payments by Method"), 'char'),
        ]
        result['totals'] = {'orders': orders, 'untaxed': untaxed or 0.0, 'total': total or 0.0, 'refunds': -(refunded or 0.0)}
        result['kpis'] = [
            {'key': 'sessions', 'label': env._("Sessions"), 'unit': 'number', 'value': len(all_ids), 'comparable': False},
            {'key': 'total', 'label': env._("Sales incl. Tax"), 'unit': 'monetary', 'value': total or 0.0, 'comparable': False},
            {'key': 'per_session', 'label': env._("Average per Session"), 'unit': 'monetary',
             'value': ratio(total, len(all_ids)), 'comparable': False},
        ]
        return result


class SessionCashReport(SessionMixin, DetailReport):
    """ Closed sessions with their cash count. """
    date_field = 'stop_at'
    closed_only = True
    default_order = 'stop_at desc, id desc'
    fields_spec = (
        ('name', _lt("Session"), 'char', False),
        ('config_id', _lt("Point of Sale"), 'char', False),
        ('user_id', _lt("Closed by"), 'char', False),
        ('stop_at', _lt("Closed"), 'datetime', False),
    )

    def domain(self, previous=False):
        return self.session_domain(previous)

    def cash_rows(self, result):
        """ Add the cash figures to the page rows; returns False if the user may not read them. """
        sessions = self.env['pos.session'].browse([row['id'] for row in result['rows']])
        try:
            cash = self.cash_statement(sessions)
        except AccessError:
            result['notes'].append(self.env._(
                "Cash figures come from the accounting cash statements, which your access rights do not cover."))
            return False
        for row in result['rows']:
            row.update(cash.get(row['id'], {}))
        return True


@register
class PosClosing(SessionCashReport):
    key = 'pos_pos_closing_report'
    title = _lt("POS Closing Report")
    notes = (_lt("Closed sessions in the period. Expected cash = opening + cash taken on orders + cash in/out; "
                 "counted cash = what the cashier declared at closing."),)

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env = self.env
        ids = [row['id'] for row in result['rows']]
        payments = self.payments_by_session(ids)
        ok = self.cash_rows(result)
        for row in result['rows']:
            methods = payments.get(row['id'], {})
            row['non_cash'] = sum(a for m, a in methods.items() if m.type != 'cash')
            row['all_payments'] = sum(methods.values())
        money = ['opening', 'orders', 'inout', 'expected', 'counted', 'difference'] if ok else []
        labels = {'opening': env._("Opening Cash"), 'orders': env._("Cash Sales"), 'inout': env._("Cash In/Out"),
                  'expected': env._("Expected Cash"), 'counted': env._("Counted Cash"),
                  'difference': env._("Difference")}
        result['columns'] += [column(k, labels[k], 'monetary', total=k in ('orders', 'inout', 'difference'))
                              for k in money]
        result['columns'] += [column('non_cash', env._("Non-cash Payments"), 'monetary', total=True),
                              column('all_payments', env._("All Payments"), 'monetary', total=True)]
        all_sessions = env['pos.session'].search(self.domain())
        page_totals = {}
        if ok:
            all_cash = self.cash_statement(all_sessions)
            for key in ('orders', 'inout', 'difference'):
                page_totals[key] = sum(v[key] for v in all_cash.values())
        all_payments = self.payments_by_session(all_sessions.ids)
        page_totals['non_cash'] = sum(a for methods in all_payments.values() for m, a in methods.items() if m.type != 'cash')
        page_totals['all_payments'] = sum(a for methods in all_payments.values() for a in methods.values())
        result['totals'] = page_totals
        result['kpis'] = [
            {'key': 'sessions', 'label': env._("Closed Sessions"), 'unit': 'number', 'value': len(all_sessions),
             'comparable': False},
            {'key': 'payments', 'label': env._("Payments Collected"), 'unit': 'monetary',
             'value': page_totals['all_payments'], 'comparable': False},
        ]
        if ok:
            result['kpis'].append({'key': 'difference', 'label': env._("Net Cash Difference"), 'unit': 'monetary',
                                   'value': page_totals['difference'], 'comparable': False})
        return result


@register
class CashDifference(SessionCashReport):
    key = 'pos_cash_difference_report'
    title = _lt("Cash Difference Report")
    filters = ('period', 'company', 'branch', 'pos_config', 'only_diff')
    notes = (_lt("Difference = counted cash - expected cash at closing. Negative = cash short, positive = cash over."),)

    @classmethod
    def selection_options(cls, env, name):
        if name == 'only_diff':
            return [['diff', env._("With a difference")], ['all', env._("All closed sessions")]]
        return []

    def compute(self, offset, limit, order):
        env = self.env
        sessions = env['pos.session'].search(self.domain(), order=self.default_order)
        try:
            cash = self.cash_statement(sessions)
        except AccessError:
            return {'notes': [env._("Cash figures come from the accounting cash statements, "
                                    "which your access rights do not cover.")]}
        rounding = {s.id: s.currency_id for s in sessions}
        if self.ctx.raw.get('only_diff', 'diff') != 'all':
            sessions = sessions.filtered(lambda s: not rounding[s.id].is_zero(cash[s.id]['difference']))
        rows = []
        for session in sessions[offset:offset + limit]:
            values = cash[session.id]
            diff = values['difference']
            status = env._("Short") if diff < 0 and not session.currency_id.is_zero(diff) else \
                env._("Over") if diff > 0 and not session.currency_id.is_zero(diff) else env._("Balanced")
            rows.append({
                'id': session.id, 'name': session.name, 'config_id': session.config_id.display_name,
                'user_id': session.user_id.display_name, 'stop_at': session.stop_at,
                'expected': values['expected'], 'counted': values['counted'], 'difference': diff, 'status': status,
                '_currency_id': session.currency_id.id,
                '_drill': {'type': 'ir.actions.act_window', 'res_model': 'pos.session', 'res_id': session.id,
                           'views': [[False, 'form']], 'target': 'current'},
            })
        diffs = [cash[s.id]['difference'] for s in sessions]
        short, over = sum(d for d in diffs if d < 0), sum(d for d in diffs if d > 0)
        return {
            'kpis': [
                {'key': 'short', 'label': env._("Cash Short"), 'unit': 'monetary', 'value': short, 'comparable': False,
                 'higher_is_better': False},
                {'key': 'over', 'label': env._("Cash Over"), 'unit': 'monetary', 'value': over, 'comparable': False},
                {'key': 'net', 'label': env._("Net Difference"), 'unit': 'monetary', 'value': short + over,
                 'comparable': False},
                {'key': 'count', 'label': env._("Sessions with a Difference"), 'unit': 'number',
                 'value': sum(1 for s in sessions if not s.currency_id.is_zero(cash[s.id]['difference'])),
                 'comparable': False},
            ],
            'columns': [
                column('name', env._("Session"), 'char'),
                column('config_id', env._("Point of Sale"), 'char'),
                column('user_id', env._("Closed by"), 'char'),
                column('stop_at', env._("Closed"), 'datetime'),
                column('expected', env._("Expected Cash"), 'monetary'),
                column('counted', env._("Counted Cash"), 'monetary'),
                column('difference', env._("Difference"), 'monetary', total=True),
                column('status', env._("Result"), 'char'),
            ],
            'rows': rows,
            'totals': {'difference': short + over},
            'count': len(sessions),
            'notes': [tr(env, n) for n in self.notes],
        }


# ----------------------------------------------------------------------
# Line / order details
# ----------------------------------------------------------------------
class PosLineDetail(PosReportMixin, DetailReport):
    default_order = 'date desc, id desc'
    currency_field = 'currency_id'

    def get_fields_spec(self):
        cashier = cashier_field(self.env, self.model)
        return tuple(
            (cashier if key == 'CASHIER' else key, label, kind, total) for key, label, kind, total in self.fields_spec)

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'pos.order', 'res_id': rec['order_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('order_id') else None


@register
class PosRefunds(PosLineDetail):
    key = 'pos_refund_report'
    title = _lt("Refund Report")
    negate = ('product_qty', 'price_subtotal_excl', 'price_total')
    fields_spec = (
        ('order_id', _lt("Refund Order"), 'char', False),
        ('date', _lt("Date"), 'datetime', False),
        ('config_id', _lt("Point of Sale"), 'char', False),
        ('session_id', _lt("Session"), 'char', False),
        ('CASHIER', _lt("Cashier"), 'char', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('product_qty', _lt("Qty Refunded"), 'float', True),
        ('price_subtotal_excl', _lt("Refunded (untaxed)"), 'monetary', True),
        ('price_total', _lt("Refunded (incl. tax)"), 'monetary', True),
    )
    kpi_measures = (
        ('price_total', _lt("Refunded (incl. tax)"), 'price_total:sum_currency', 'monetary', False),
        ('orders', _lt("Refund Orders"), 'order_id:count_distinct', 'integer', False),
    )
    notes = (_lt("Lines of POS refund orders, shown as positive amounts."),)

    def domain(self, previous=False, refunds=True):
        return super().domain(previous) + [('order_id.is_refund', '=', refunds)]

    def kpis(self):
        kpis = super().kpis()
        refunded = next(k['value'] for k in kpis if k['key'] == 'price_total') or 0.0
        [(sales,)] = self.env[self.model]._read_group(self.domain(refunds=False), [], ['price_total:sum_currency'])
        kpis.append({'key': 'rate', 'label': self.env._("Refund Rate (vs sales)"), 'unit': 'percent',
                     'value': ratio(refunded, sales, 100.0), 'comparable': False, 'higher_is_better': False})
        return kpis


@register
class PosDiscounts(PosLineDetail):
    key = 'pos_discount_report'
    title = _lt("Discount Report")
    default_order = 'total_discount desc, id desc'
    fields_spec = (
        ('order_id', _lt("Order"), 'char', False),
        ('date', _lt("Date"), 'datetime', False),
        ('config_id', _lt("Point of Sale"), 'char', False),
        ('CASHIER', _lt("Cashier"), 'char', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('product_qty', _lt("Qty"), 'float', True),
        ('total_discount', _lt("Discount"), 'monetary', True),
        ('price_subtotal_excl', _lt("Untaxed after Discount"), 'monetary', True),
        ('price_total', _lt("Total"), 'monetary', True),
    )
    kpi_measures = (
        ('total_discount', _lt("Discounts Given"), 'total_discount:sum_currency', 'monetary', False),
        ('orders', _lt("Discounted Orders"), 'order_id:count_distinct', 'integer', False),
    )
    notes = (_lt("Order lines with a discount, as computed by Odoo's POS analysis (quantity x unit price x discount %)."),)

    def domain(self, previous=False):
        return super().domain(previous) + [('total_discount', '!=', 0)]

    def kpis(self):
        kpis = super().kpis()
        discount = next(k['value'] for k in kpis if k['key'] == 'total_discount') or 0.0
        [(sales,)] = self.env[self.model]._read_group(PosReportMixin.domain(self), [], ['price_subtotal_excl:sum_currency'])
        kpis.append({'key': 'rate', 'label': self.env._("Discount Rate (all POS sales)"), 'unit': 'percent',
                     'value': ratio(discount, (sales or 0.0) + discount, 100.0), 'comparable': False})
        return kpis


@register
class PosOrderDetails(PosReportMixin, DetailReport):
    key = 'pos_pos_order_details'
    title = _lt("POS Order Details")
    model = 'pos.order'
    required_models = ('pos.order', 'pos.payment')
    date_field = 'date_order'
    default_order = 'date_order desc, id desc'
    currency_field = 'currency_id'
    filters = ('period', 'company', 'branch', 'pos_config', 'cashier', 'customer', 'payment_method', 'state')
    fields_spec = (
        ('name', _lt("Order"), 'char', False),
        ('date_order', _lt("Date"), 'datetime', False),
        ('config_id', _lt("Point of Sale"), 'char', False),
        ('session_id', _lt("Session"), 'char', False),
        ('CASHIER', _lt("Cashier"), 'char', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('amount_tax', _lt("Tax"), 'monetary', True),
        ('amount_total', _lt("Total"), 'monetary', True),
        ('state', _lt("Status"), 'char', False),
    )
    extra_fields = ('is_refund',)
    kpi_measures = (
        ('amount_total', _lt("Total incl. Tax"), 'amount_total:sum_currency', 'monetary', True),
        ('orders', _lt("Orders"), '__count', 'integer', True),
    )

    @classmethod
    def selection_options(cls, env, name):
        if name == 'state':
            return [[k, v] for k, v in env['pos.order']._fields['state']._description_selection(env)]
        return []

    def get_fields_spec(self):
        cashier = cashier_field(self.env, 'pos.order')
        return tuple((cashier if k == 'CASHIER' else k, l, kind, t) for k, l, kind, t in self.fields_spec)

    def domain(self, previous=False):
        ctx = self.ctx
        domain = super().domain(previous)
        if ctx.state:
            domain = [d for d in domain if not (isinstance(d, tuple) and d[0] == 'state')] + [('state', '=', ctx.state)]
        if ctx.ids('payment_method_ids'):
            domain.append(('payment_ids.payment_method_id', 'in', ctx.ids('payment_method_ids')))
        return domain

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env = self.env
        ids = [row['id'] for row in result['rows']]
        methods = defaultdict(list)
        for order_rec, method in env['pos.payment']._read_group(
                [('pos_order_id', 'in', ids), ('is_change', '=', False)], ['pos_order_id', 'payment_method_id'], []):
            methods[order_rec.id].append(method.display_name)
        discounts = {}
        if 'report.pos.order' in env:
            discounts = {o.id: d for o, d in env['report.pos.order']._read_group(
                [('order_id', 'in', ids)], ['order_id'], ['total_discount:sum'])}
        state_labels = dict(env['pos.order']._fields['state']._description_selection(env))
        refund_ids = set(env['pos.order'].search([('id', 'in', ids), ('is_refund', '=', True)]).ids)
        for row in result['rows']:
            row['payment_methods'] = ', '.join(methods.get(row['id'], []))
            row['discount'] = discounts.get(row['id']) or 0.0
            row['refund'] = -row['amount_total'] if row['id'] in refund_ids else 0.0
            row['state'] = state_labels.get(row['state'], row['state'])
        result['columns'] += [
            column('discount', env._("Discount"), 'monetary'),
            column('refund', env._("Refund Amount"), 'monetary'),
            column('payment_methods', env._("Payment Method"), 'char'),
        ]
        [(refunded,)] = env['pos.order']._read_group(self.domain() + [('is_refund', '=', True)], [],
                                                     ['amount_total:sum_currency'])
        result['kpis'].append({'key': 'refunds', 'label': env._("Refunds"), 'unit': 'monetary',
                               'value': -(refunded or 0.0), 'comparable': False, 'higher_is_better': False})
        return result
