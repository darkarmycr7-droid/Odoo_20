""" Customer and supplier reports.

Customers are read from Odoo's Sales Analysis (sale.report: confirmed sales
orders and, when pos_sale is installed, POS orders), suppliers from the
Purchase Analysis (purchase.report: confirmed purchase orders), with the same
rules as the Sales and Purchase reports, so the figures agree with them.
Balances, outstanding documents and payments come from posted journal items
(same engine as the Accounting reports).

A "customer" is a contact Odoo marks as a customer (customer rank) or who has
bought; a "supplier" is one marked as a vendor, who has a purchase order or a
vendor price list entry. Odoo's ranks alone are not enough: they are only
raised by some flows (demo POS customers, for instance, have none).
"""
from collections import defaultdict
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tools.translate import LazyTranslate

from .accounting import AccountsReceivable, AccountingMixin, SupplierOutstanding
from .generic import DetailReport, column, ratio, sum_by_company
from .period import tr
from .purchase import PO_EXCLUDED_STATES, PurchaseMixin, SupplierPurchase
from .registry import BaseReport, growth, register
from .sales import (InactiveCustomers, SalesComparison, SalesCustomerFrequency, SalesProfitability,
                    SalesReportMixin, TopCustomers)

_lt = LazyTranslate(__name__)


def can_see_balances(env):
    return env.user.has_group('account.group_account_readonly') or env.user.has_group('account.group_account_invoice')


def sort_rows(rows, order, allowed, default):
    """ Sort dict rows in Python by 'key asc|desc' (None values last). Returns the effective order. """
    key, direction = default
    if order and len(order.split()) == 2 and order.split()[0] in allowed and order.split()[1] in ('asc', 'desc'):
        key, direction = order.split()

    def value(row):
        v = row.get(key)
        return v.lower() if isinstance(v, str) else v
    present = [r for r in rows if value(r) is not None]
    missing = [r for r in rows if value(r) is None]
    present.sort(key=value, reverse=direction == 'desc')
    rows[:] = present + missing
    return f"{key} {direction}"


# ----------------------------------------------------------------------
# Directories: customer list and supplier list
# ----------------------------------------------------------------------
class PartnerDirectory(BaseReport):
    """ One row per partner, with activity in the period and the balance (accounting users only). """
    rank_field = 'customer_rank'
    party_label = _lt("Customer")
    activity_model = None
    count_agg = date_agg = amount_agg = None
    balance_type, balance_sign = 'asset_receivable', 1
    contact_user_field = 'user_id'          # partner field filtered by the salesperson / buyer filter

    def activity_domain(self, dated=True):
        raise NotImplementedError

    def extra_partner_ids(self):
        return set()

    def partner_company_domain(self):
        return ['|', ('company_id', '=', False), ('company_id', 'in', self.ctx.companies.ids)]

    def partner_ids(self):
        env, ctx = self.env, self.ctx
        Model = env[self.activity_model]
        active = {p.id for p, _n in Model._read_group(self.activity_domain(dated=False) + [('partner_id', '!=', False)],
                                                     ['partner_id'], ['__count'])}
        ranked_domain = [(self.rank_field, '>', 0)] + self.partner_company_domain()
        if ctx.ids('user_ids') and self.contact_user_field:
            ranked_domain += [(self.contact_user_field, 'in', ctx.ids('user_ids'))]
        ranked = set(env['res.partner'].search(ranked_domain).ids)
        return active | ranked | self.extra_partner_ids(), active

    def extra_columns(self, partners):
        """ (columns, {partner id: {key: value}}) shown after the contact details. """
        return [], {}

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        Partner = env['res.partner']
        Model = env[self.activity_model]
        ids, ever_active = self.partner_ids()
        allowed = {'group': 'complete_name', 'create_date': 'create_date', 'city': 'city'}
        key, direction = 'group', 'asc'
        if order and len(order.split()) == 2 and order.split()[0] in allowed and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        partners = Partner.search([('id', 'in', list(ids))], order=f"{allowed[key]} {direction}, id",
                                  offset=offset, limit=limit)
        page = partners.ids
        dated = self.activity_domain() + [('partner_id', 'in', page)]
        period = {p.id: (n, amount) for p, n, amount in Model._read_group(dated, ['partner_id'], [self.count_agg, self.amount_agg])}
        last = {p.id: d for p, d in Model._read_group(
            self.activity_domain(dated=False) + [('partner_id', 'in', page), (self.date_field, '<=', ctx.end_datetime(ctx.date_to))],
            ['partner_id'], [self.date_agg])}
        balances = {}
        show_balance = can_see_balances(env)
        if show_balance and page:
            balances = {p.id: self.balance_sign * amount for (p,), amount in sum_by_company(
                ctx, 'account.move.line', [('account_id.account_type', '=', self.balance_type), ('parent_state', '=', 'posted'),
                                           ('partner_id', 'in', page)], ['partner_id'], 'balance:sum').items()}
        extra_cols, extra = self.extra_columns(partners)
        rows = []
        for partner in partners:
            n, amount = period.get(partner.id, (0, 0.0))
            row = {
                'id': partner.id, 'group': partner.display_name, 'email': partner.email or '', 'phone': partner.phone or '',
                'city': partner.city or '', 'country': partner.country_id.name or '',
                'contact_user': partner[self.contact_user_field].name or '' if self.contact_user_field else '',
                'create_date': fields.Datetime.to_string(partner.create_date),
                'orders': n, 'amount': amount or 0.0,
                'last': fields.Datetime.to_string(last[partner.id]) if last.get(partner.id) else None,
                **extra.get(partner.id, {}),
                '_drill': {'type': 'ir.actions.act_window', 'res_model': 'res.partner', 'res_id': partner.id,
                           'views': [[False, 'form']], 'target': 'current'},
            }
            if show_balance:
                row['balance'] = balances.get(partner.id, 0.0)
            rows.append(row)
        [(count_period,)] = Model._read_group(self.activity_domain() + [('partner_id', 'in', list(ids))], [], ['partner_id:count_distinct'])
        [(total_amount,)] = Model._read_group(self.activity_domain() + [('partner_id', 'in', list(ids))], [], [self.amount_agg])
        party = tr(env, self.party_label)
        columns = [
            column('group', party, 'char', sortable='group'),
            column('email', env._("Email"), 'char'),
            column('phone', env._("Phone"), 'char'),
            column('city', env._("City"), 'char', sortable='city'),
            column('country', env._("Country"), 'char'),
        ]
        if self.contact_user_field:
            columns.append(column('contact_user', self.contact_user_label(), 'char'))
        columns += extra_cols + [
            column('create_date', env._("Created"), 'datetime', sortable='create_date'),
            column('orders', env._("Orders in Period"), 'integer'),
            column('amount', env._("Untaxed in Period"), 'monetary'),
            column('last', env._("Last Order"), 'datetime'),
        ]
        if show_balance:
            columns.append(column('balance', self.balance_label(), 'monetary'))
        return {
            'kpis': [
                {'key': 'partners', 'label': env._("%s Records", party), 'unit': 'number', 'value': len(ids), 'comparable': False},
                {'key': 'active', 'label': env._("Ordered in Period"), 'unit': 'number', 'value': count_period or 0, 'comparable': False},
                {'key': 'never', 'label': env._("No Order Yet"), 'unit': 'number', 'value': len(ids - ever_active),
                 'comparable': False, 'higher_is_better': False},
                {'key': 'amount', 'label': env._("Untaxed in Period"), 'unit': 'monetary', 'value': total_amount or 0.0,
                 'comparable': False},
            ],
            'columns': columns, 'rows': rows, 'totals': {}, 'count': len(ids), 'order': f"{key} {direction}",
            'notes': [self.directory_note()] + ([] if show_balance else [env._(
                "Balances are shown to accounting users only.")]),
        }


@register
class CustomerList(SalesReportMixin, PartnerDirectory):
    key = 'customer_complete_customer_list'
    title = _lt("Complete Customer List")
    filters = ('period', 'company', 'branch', 'channel', 'salesperson')
    activity_model = 'sale.report'
    date_field = 'date'
    count_agg, date_agg, amount_agg = 'order_reference:count_distinct', 'date:max', 'price_subtotal:sum'

    def activity_domain(self, dated=True):
        return self.base_domain(dated=dated)

    def contact_user_label(self):
        return self.env._("Salesperson")

    def balance_label(self):
        return self.env._("Receivable Balance")

    def directory_note(self):
        return self.env._("Every contact marked as a customer in Odoo or who has a confirmed sales or POS order. "
                          "Orders and amounts in the period come from the Sales Analysis; last order = latest order "
                          "up to the end of the period; balance = posted receivable balance today.")


@register
class SupplierList(PurchaseMixin, PartnerDirectory):
    key = 'supplier_supplier_list'
    title = _lt("Supplier List")
    filters = ('period', 'company', 'branch', 'buyer')
    rank_field = 'supplier_rank'
    party_label = _lt("Supplier")
    activity_model = 'purchase.report'
    date_field = 'date_approve'
    count_agg, date_agg, amount_agg = 'order_id:count_distinct', 'date_approve:max', 'untaxed_total:sum'
    balance_type, balance_sign = 'liability_payable', -1
    contact_user_field = None

    def activity_domain(self, dated=True):
        return self.base_domain(dated=dated)

    def supplierinfo_domain(self):
        return ['|', ('company_id', '=', False), ('company_id', 'in', self.ctx.companies.ids)]

    def extra_partner_ids(self):
        if 'product.supplierinfo' not in self.env:
            return set()
        return {p.id for p, _n in self.env['product.supplierinfo']._read_group(self.supplierinfo_domain(), ['partner_id'], ['__count'])}

    def extra_columns(self, partners):
        env = self.env
        terms = {p.id: {'terms': p.property_supplier_payment_term_id.name or ''} for p in partners}
        columns = [column('terms', env._("Payment Terms"), 'char')]
        if 'product.supplierinfo' in env:
            for partner, n in env['product.supplierinfo']._read_group(
                    self.supplierinfo_domain() + [('partner_id', 'in', partners.ids)], ['partner_id'], ['product_tmpl_id:count_distinct']):
                terms[partner.id]['pricelist'] = n
            columns.append(column('pricelist', env._("Products on Price List"), 'integer'))
        return columns, terms

    def balance_label(self):
        return self.env._("Payable Balance")

    def directory_note(self):
        return self.env._("Every contact marked as a vendor in Odoo, with a confirmed purchase order or on a vendor "
                          "price list. Orders and amounts in the period come from the Purchase Analysis (by "
                          "confirmation date); balance = posted payable balance today, owed to the supplier.")


# ----------------------------------------------------------------------
# Customers: ranking, new, inactive, no recent purchase
# ----------------------------------------------------------------------
@register
class TopCustomersBySales(TopCustomers):
    key = 'customer_top_customers_by_sales'
    title = _lt("Top Customers by Sales")
    compare = True


@register
class CustomerInactive(InactiveCustomers):
    key = 'customer_inactive_customers'
    title = _lt("Inactive Customers")


@register
class NewCustomers(SalesReportMixin, BaseReport):
    key = 'customer_new_customer_report'
    title = _lt("New Customer Report")
    filters = ('period', 'company', 'branch', 'channel', 'salesperson')

    def new_groups(self, start, end, order=None, offset=0, limit=None):
        """ Customers whose first order (ever, with these filters) is in [start, end], with their orders up to ``end``. """
        ctx = self.ctx
        domain = self.base_domain(dated=False) + [('partner_id', '!=', False), ('date', '<=', ctx.end_datetime(end))]
        return self.env['sale.report']._read_group(
            domain, ['partner_id'], ['date:min', 'order_reference:count_distinct', 'price_subtotal:sum', 'price_total:sum'],
            having=[('date:min', '>=', ctx.utc_start(start))], order=order, offset=offset, limit=limit)

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        orders = {'first': 'date:min', 'orders': 'order_reference:count_distinct', 'untaxed': 'price_subtotal:sum',
                  'total': 'price_total:sum'}
        key, direction = 'first', 'desc'
        if order and len(order.split()) == 2 and order.split()[0] in orders and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        every = self.new_groups(ctx.date_from, ctx.date_to)
        previous = self.new_groups(ctx.prev_from, ctx.prev_to)
        page = self.new_groups(ctx.date_from, ctx.date_to, order=f"{orders[key]} {direction}, partner_id",
                               offset=offset, limit=limit)
        [(period_sales,)] = env['sale.report']._read_group(self.domain(), [], ['price_subtotal:sum'])
        new_sales = sum(g[3] or 0.0 for g in every)
        rows = [{
            'id': partner.id, 'group': partner.display_name, 'first': fields.Datetime.to_string(first),
            'orders': n, 'untaxed': untaxed or 0.0, 'total': total or 0.0,
            '_drill': self.act_window(partner.display_name, 'sale.report', self.domain() + [('partner_id', '=', partner.id)],
                                      views=('list', 'pivot')),
        } for partner, first, n, untaxed, total in page]
        by_month = defaultdict(int)
        for _p, first, *_r in every:
            by_month[ctx.local_date(first).replace(day=1)] += 1
        months = sorted(by_month)
        return {
            'kpis': [
                {'key': 'new', 'label': env._("New Customers"), 'unit': 'number', 'value': len(every), 'previous': len(previous),
                 'growth': growth(len(every), len(previous)), 'comparable': True},
                {'key': 'untaxed', 'label': env._("Sales from New Customers"), 'unit': 'monetary', 'value': new_sales,
                 'previous': sum(g[3] or 0.0 for g in previous), 'growth': growth(new_sales, sum(g[3] or 0.0 for g in previous)),
                 'comparable': True},
                {'key': 'share', 'label': env._("Share of Period Sales"), 'unit': 'percent',
                 'value': ratio(new_sales, period_sales, 100.0), 'comparable': False},
            ],
            'charts': [{
                'key': 'months', 'title': env._("New customers by month of first order"), 'subtitle': ctx.period_label,
                'type': 'bar', 'unit': 'number', 'labels': [m.strftime('%B %Y') for m in months],
                'datasets': [{'label': env._("New Customers"), 'data': [by_month[m] for m in months], 'slot': 1}],
            }] if len(months) > 1 else [],
            'columns': [
                column('group', env._("Customer"), 'char'),
                column('first', env._("First Order"), 'datetime', sortable='first'),
                column('orders', env._("Orders"), 'integer', total=True, sortable='orders'),
                column('untaxed', env._("Untaxed"), 'monetary', total=True, sortable='untaxed'),
                column('total', env._("Total"), 'monetary', total=True, sortable='total'),
            ],
            'rows': rows, 'count': len(every), 'order': f"{key} {direction}",
            'totals': {'orders': sum(g[2] for g in every), 'untaxed': new_sales, 'total': sum(g[4] or 0.0 for g in every)},
            'notes': [env._("Customers whose first confirmed order ever (with the selected channel, company and "
                            "salesperson) falls in the period, with all their orders in the period.")],
        }


class NoRecentPurchase(SalesReportMixin, BaseReport):
    """ Customers with no order in the last N days (as of today). """
    days = 30
    filters = ('company', 'branch', 'channel', 'salesperson')
    snapshot = True

    def snapshot_label(self):
        return self.env._("No order in the last %(days)s days: since %(date)s (today %(today)s)", days=self.days,
                          date=self.ctx.fmt_date(self.cutoff), today=self.ctx.fmt_date(self.ctx.today))

    @property
    def cutoff(self):
        return self.ctx.today - timedelta(days=self.days - 1)

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        SaleReport = env['sale.report']
        undated = self.base_domain(dated=False) + [('partner_id', '!=', False)]
        history = {p.id: (last, n, amount) for p, last, n, amount in SaleReport._read_group(
            undated, ['partner_id'], ['date:max', 'order_reference:count_distinct', 'price_subtotal:sum'])}
        ranked_domain = [('customer_rank', '>', 0), '|', ('company_id', '=', False), ('company_id', 'in', ctx.companies.ids)]
        if ctx.ids('user_ids'):
            ranked_domain.append(('user_id', 'in', ctx.ids('user_ids')))
        customers = set(history) | set(env['res.partner'].search(ranked_domain).ids)
        cutoff = ctx.utc_start(self.cutoff)
        recent = {pid for pid, (last, _n, _a) in history.items() if last and last >= cutoff}
        rows = []
        for pid in customers - recent:
            last, n, amount = history.get(pid, (None, 0, 0.0))
            rows.append({'id': pid, 'last': fields.Datetime.to_string(last) if last else None,
                         'days': (ctx.today - ctx.local_date(last)).days if last else None,
                         'orders': n, 'untaxed': amount or 0.0})
        names = {p.id: p for p in env['res.partner'].browse([r['id'] for r in rows])}
        for row in rows:
            row['group'] = names[row['id']].display_name
        effective = sort_rows(rows, order, ('group', 'last', 'days', 'orders', 'untaxed'), ('untaxed', 'desc'))
        page = rows[offset:offset + limit]
        for row in page:
            partner = names[row['id']]
            row.update(phone=partner.phone or '', email=partner.email or '', salesperson=partner.user_id.name or '',
                       _drill={'type': 'ir.actions.act_window', 'res_model': 'res.partner', 'res_id': partner.id,
                               'views': [[False, 'form']], 'target': 'current'})
        never = sum(1 for r in rows if not r['orders'])
        lost = sum(r['untaxed'] for r in rows)
        return {
            'kpis': [
                {'key': 'without', 'label': env._("Customers Without Orders"), 'unit': 'number', 'value': len(rows),
                 'comparable': False, 'higher_is_better': False},
                {'key': 'never', 'label': env._("Never Ordered"), 'unit': 'number', 'value': never, 'comparable': False},
                {'key': 'recent', 'label': env._("Ordered in the Last %s Days", self.days), 'unit': 'number',
                 'value': len(recent), 'comparable': False},
                {'key': 'lifetime', 'label': env._("Their Lifetime Sales"), 'unit': 'monetary', 'value': lost, 'comparable': False},
            ],
            'columns': [
                column('group', env._("Customer"), 'char', sortable='group'),
                column('last', env._("Last Order"), 'datetime', sortable='last'),
                column('days', env._("Days Since Last Order"), 'integer', sortable='days'),
                column('orders', env._("Lifetime Orders"), 'integer', total=True, sortable='orders'),
                column('untaxed', env._("Lifetime Untaxed Sales"), 'monetary', total=True, sortable='untaxed'),
                column('salesperson', env._("Salesperson"), 'char'),
                column('phone', env._("Phone"), 'char'),
                column('email', env._("Email"), 'char'),
            ],
            'rows': page, 'count': len(rows), 'order': effective,
            'totals': {'orders': sum(r['orders'] for r in rows), 'untaxed': lost},
            'notes': [env._("Customers (marked as customers in Odoo, or who have ordered) with no confirmed sales or POS "
                            "order in the last %s days, today included. Customers who never ordered are listed too.",
                            self.days)],
        }


@register
class NoPurchase30(NoRecentPurchase):
    key = 'customer_customers_without_purchases_in_30_days'
    title = _lt("Customers Without Purchases in 30 Days")
    days = 30


@register
class NoPurchase60(NoRecentPurchase):
    key = 'customer_customers_without_purchases_in_60_days'
    title = _lt("Customers Without Purchases in 60 Days")
    days = 60


@register
class NoPurchase90(NoRecentPurchase):
    key = 'customer_customers_without_purchases_in_90_days'
    title = _lt("Customers Without Purchases in 90 Days")
    days = 90


# ----------------------------------------------------------------------
# Order histories (one row per order)
# ----------------------------------------------------------------------
class OrderHistory(BaseReport):
    """ One row per order from an analysis model (lines grouped by order). """
    model = None
    order_groupby = ()
    order_fields = {}       # sort key -> aggregate
    default_sort = ('date', 'desc')

    def row_for(self, group):
        raise NotImplementedError

    def measures(self):
        raise NotImplementedError

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        Model = env[self.model]
        measures = self.measures()   # [(key, label, aggregate, kind, total)]
        aggs = [m[2] for m in measures]
        key, direction = self.default_sort
        sortable = {m[0]: m[2] for m in measures}
        if order and len(order.split()) == 2 and order.split()[0] in sortable and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        domain = self.domain()
        [(count,)] = Model._read_group(domain, [], [self.count_agg])
        groups = Model._read_group(domain, list(self.order_groupby), aggs, order=f"{sortable[key]} {direction}",
                                   offset=offset, limit=limit)
        rows = [self.row_for(group, measures) for group in groups]
        [totals_raw] = Model._read_group(domain, [], [m[2] for m in measures if m[4]])
        totals = dict(zip([m[0] for m in measures if m[4]], (v or 0.0 for v in totals_raw)))
        [prev_raw] = Model._read_group(self.domain(previous=True), [], [self.count_agg, self.amount_agg])
        prev_count, prev_amount = prev_raw[0] or 0, prev_raw[1] or 0.0
        amount = totals.get('untaxed', 0.0)
        [(partners,)] = Model._read_group(domain, [], ['partner_id:count_distinct'])
        months = Model._read_group(domain, [f"{self.date_field}:month"], [self.amount_agg], order=f"{self.date_field}:month asc")
        return {
            'kpis': [
                {'key': 'orders', 'label': env._("Orders"), 'unit': 'number', 'value': count, 'previous': prev_count,
                 'growth': growth(count, prev_count), 'comparable': True},
                {'key': 'untaxed', 'label': env._("Untaxed"), 'unit': 'monetary', 'value': amount, 'previous': prev_amount,
                 'growth': growth(amount, prev_amount), 'comparable': True},
                {'key': 'aov', 'label': env._("Avg. Order"), 'unit': 'monetary', 'value': ratio(amount, count), 'comparable': False},
                {'key': 'partners', 'label': tr(env, self.partners_label), 'unit': 'number', 'value': partners, 'comparable': False},
            ],
            'charts': [{
                'key': 'months', 'title': env._("Untaxed by month"), 'subtitle': ctx.period_label, 'type': 'bar',
                'unit': 'monetary', 'labels': [m.strftime('%B %Y') for m, _v in months],
                'datasets': [{'label': env._("Untaxed"), 'data': [v or 0.0 for _m, v in months], 'slot': 1}],
            }] if len(months) > 1 else [],
            'columns': self.head_columns() + [column(k, tr(env, label), kind, total=total, sortable=k)
                                              for k, label, _agg, kind, total in measures],
            'rows': rows, 'totals': totals, 'count': count, 'order': f"{key} {direction}",
            'notes': [tr(env, self.history_note)],
        }


@register
class CustomerPurchaseHistory(SalesReportMixin, OrderHistory):
    key = 'customer_customer_purchase_history'
    title = _lt("Customer Purchase History")
    model = 'sale.report'
    date_field = 'date'
    order_groupby = ('order_reference', 'name', 'partner_id', 'user_id')
    count_agg, amount_agg = 'order_reference:count_distinct', 'price_subtotal:sum'
    partners_label = _lt("Customers")
    history_note = _lt("One row per confirmed sales or POS order of a known customer in the period (Sales Analysis; "
                       "anonymous POS sales are left out). With a product or category filter, amounts cover the "
                       "matching lines only.")

    def domain(self, previous=False):
        return super().domain(previous) + [('partner_id', '!=', False)]

    def measures(self):
        return [('date', _lt("Date"), 'date:max', 'datetime', False),
                ('qty', _lt("Qty Ordered"), 'product_uom_qty:sum', 'float', True),
                ('untaxed', _lt("Untaxed"), 'price_subtotal:sum', 'monetary', True),
                ('total', _lt("Total"), 'price_total:sum', 'monetary', True)]

    def head_columns(self):
        env = self.env
        return [column('group', env._("Order"), 'char'), column('channel', env._("Channel"), 'char'),
                column('partner', env._("Customer"), 'char'), column('user', env._("Salesperson"), 'char')]

    def row_for(self, group, measures):
        ref, name, partner, user, *values = group
        model, res_id = ref.split(',') if ref and ',' in ref else (None, None)
        row = {'id': ref, 'group': name or ref, 'channel': self.env._("Point of Sale") if model == 'pos.order' else self.env._("Sales Order"),
               'partner': partner.display_name if partner else '', 'user': user.name if user else '',
               '_drill': {'type': 'ir.actions.act_window', 'res_model': model, 'res_id': int(res_id),
                          'views': [[False, 'form']], 'target': 'current'} if model else None}
        for (key, _l, _a, kind, _t), value in zip(measures, values):
            row[key] = fields.Datetime.to_string(value) if kind == 'datetime' and value else (value or 0.0)
        return row


@register
class SupplierPurchaseHistory(PurchaseMixin, OrderHistory):
    key = 'supplier_supplier_purchase_history'
    title = _lt("Supplier Purchase History")
    model = 'purchase.report'
    order_groupby = ('order_id', 'partner_id', 'user_id')
    count_agg, amount_agg = 'order_id:count_distinct', 'untaxed_total:sum'
    partners_label = _lt("Suppliers")
    history_note = _lt("One row per confirmed purchase order, by confirmation date (Purchase Analysis). With a "
                       "product or category filter, amounts cover the matching lines only.")

    def measures(self):
        return [('date', _lt("Confirmed"), 'date_approve:max', 'datetime', False),
                ('qty', _lt("Qty Ordered"), 'qty_ordered:sum', 'float', True),
                ('received', _lt("Qty Received"), 'qty_received:sum', 'float', True),
                ('billed', _lt("Qty Billed"), 'qty_billed:sum', 'float', True),
                ('untaxed', _lt("Untaxed"), 'untaxed_total:sum', 'monetary', True),
                ('total', _lt("Total"), 'price_total:sum', 'monetary', True)]

    def head_columns(self):
        env = self.env
        return [column('group', env._("Order"), 'char'), column('partner', env._("Supplier"), 'char'),
                column('user', env._("Buyer"), 'char')]

    def row_for(self, group, measures):
        order, partner, user, *values = group
        row = {'id': order.id, 'group': order.display_name, 'partner': partner.display_name if partner else '',
               'user': user.name if user else '',
               '_drill': {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'res_id': order.id,
                          'views': [[False, 'form']], 'target': 'current'}}
        for (key, _l, _a, kind, _t), value in zip(measures, values):
            row[key] = fields.Datetime.to_string(value) if kind == 'datetime' and value else (value or 0.0)
        return row


# ----------------------------------------------------------------------
# Customer balances, comparison, profitability, frequency, segmentation
# ----------------------------------------------------------------------
@register
class CustomerOutstandingBalances(AccountsReceivable):
    key = 'customer_customer_outstanding_balances'
    title = _lt("Customer Outstanding Balances")


@register
class CustomerSalesComparison(SalesComparison):
    key = 'customer_customer_sales_comparison'
    title = _lt("Customer Sales Comparison")
    filters = ('period', 'company', 'branch', 'channel', 'customer', 'product', 'category', 'salesperson')
    dimension_choices = ('customer',)


@register
class CustomerProfitability(SalesProfitability):
    key = 'customer_customer_profitability'
    title = _lt("Customer Profitability")
    filters = ('period', 'company', 'branch', 'channel', 'customer', 'product', 'category', 'salesperson')
    dimension_choices = ('customer',)


@register
class CustomerFrequency(SalesCustomerFrequency):
    key = 'customer_customer_purchase_frequency'
    title = _lt("Customer Purchase Frequency")


SEGMENTS = (('A', _lt("A – Key customers")), ('B', _lt("B – Regular customers")), ('C', _lt("C – Occasional customers")))
ACTIVITY = ((30, _lt("Active")), (90, _lt("Slipping")), (None, _lt("Lapsed")))


@register
class CustomerSegmentation(SalesReportMixin, BaseReport):
    key = 'customer_customer_segmentation'
    title = _lt("Customer Segmentation")
    filters = ('period', 'company', 'branch', 'channel', 'dimension', 'salesperson')
    filter_labels = {'dimension': _lt("Show")}

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [['all', env._("All customers")]] + [[k, tr(env, label)] for k, label in SEGMENTS]
        return super().selection_options(env, name)

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        SaleReport = env['sale.report']
        groups = SaleReport._read_group(self.domain() + [('partner_id', '!=', False)], ['partner_id'],
                                        ['order_reference:count_distinct', 'price_subtotal:sum'],
                                        order='price_subtotal:sum desc, partner_id')
        positive = sum(max(g[2] or 0.0, 0.0) for g in groups)
        last = {p.id: d for p, d in SaleReport._read_group(
            self.base_domain(dated=False) + [('partner_id', 'in', [g[0].id for g in groups]),
                                             ('date', '<=', ctx.end_datetime(ctx.date_to))], ['partner_id'], ['date:max'])}
        labels = {k: tr(env, label) for k, label in SEGMENTS}
        rows, cumulative = [], 0.0
        for partner, n, untaxed in groups:
            untaxed = untaxed or 0.0
            before = ratio(cumulative, positive, 100.0) or 0.0
            segment = 'C' if untaxed <= 0 else 'A' if before < 80 else 'B' if before < 95 else 'C'
            cumulative += max(untaxed, 0.0)
            days = (ctx.date_to - ctx.local_date(last[partner.id])).days if last.get(partner.id) else None
            activity = next(tr(env, label) for limit_days, label in ACTIVITY if limit_days is None or (days or 0) <= limit_days)
            rows.append({'id': partner.id, 'group': partner.display_name, 'segment': segment, 'segment_label': labels[segment],
                         'orders': n, 'untaxed': untaxed, 'share': ratio(untaxed, positive, 100.0),
                         'cumulative': ratio(cumulative, positive, 100.0), 'aov': ratio(untaxed, n),
                         'last': fields.Datetime.to_string(last[partner.id]) if last.get(partner.id) else None,
                         'days': days, 'activity': activity,
                         '_drill': self.act_window(partner.display_name, 'sale.report',
                                                   self.domain() + [('partner_id', '=', partner.id)], views=('list', 'pivot'))})
        summary = {k: {'count': 0, 'untaxed': 0.0} for k, _l in SEGMENTS}
        for row in rows:
            summary[row['segment']]['count'] += 1
            summary[row['segment']]['untaxed'] += row['untaxed']
        shown = self.ctx.raw.get('dimension')
        if shown in summary:
            rows = [r for r in rows if r['segment'] == shown]
        effective = sort_rows(rows, order, ('group', 'orders', 'untaxed', 'days', 'aov'), ('untaxed', 'desc'))
        seg_keys = [k for k, _l in SEGMENTS]
        return {
            'kpis': [{'key': f'seg_{k}', 'label': labels[k], 'unit': 'number', 'value': summary[k]['count'], 'comparable': False}
                     for k in seg_keys] + [
                {'key': 'a_share', 'label': env._("Sales from A Customers"), 'unit': 'percent',
                 'value': ratio(summary['A']['untaxed'], positive, 100.0), 'comparable': False}],
            'charts': [
                {'key': 'sales', 'title': env._("Untaxed sales by segment"), 'subtitle': ctx.period_label, 'type': 'bar',
                 'unit': 'monetary', 'labels': [labels[k] for k in seg_keys],
                 'datasets': [{'label': env._("Untaxed"), 'data': [summary[k]['untaxed'] for k in seg_keys], 'slot': 1}]},
                {'key': 'customers', 'title': env._("Customers by segment"), 'subtitle': ctx.period_label, 'type': 'bar',
                 'unit': 'number', 'labels': [labels[k] for k in seg_keys],
                 'datasets': [{'label': env._("Customers"), 'data': [summary[k]['count'] for k in seg_keys], 'slot': 1}]},
            ] if rows else [],
            'columns': [
                column('group', env._("Customer"), 'char', sortable='group'),
                column('segment_label', env._("Segment"), 'char'),
                column('orders', env._("Orders"), 'integer', total=True, sortable='orders'),
                column('untaxed', env._("Untaxed"), 'monetary', total=True, sortable='untaxed'),
                column('share', env._("Share"), 'percent'),
                column('cumulative', env._("Cumulative Share"), 'percent'),
                column('aov', env._("Avg. Order"), 'monetary', sortable='aov'),
                column('last', env._("Last Order"), 'datetime'),
                column('days', env._("Days Since"), 'integer', sortable='days'),
                column('activity', env._("Activity"), 'char'),
            ],
            'rows': rows[offset:offset + limit], 'count': len(rows), 'order': effective,
            'totals': {'orders': sum(r['orders'] for r in rows), 'untaxed': sum(r['untaxed'] for r in rows)},
            'notes': [env._("ABC segmentation of the customers who bought in the period, by untaxed sales: A = the "
                            "largest customers making the first 80% of sales, B = the next 15%, C = the last 5% (and "
                            "customers with net returns). Activity at the end of the period: Active = ordered within 30 "
                            "days, Slipping = 31-90 days, Lapsed = over 90 days. Choose a long period (e.g. this year) "
                            "for meaningful segments.")],
        }


# ----------------------------------------------------------------------
# Suppliers: ranking, balances, payments, products, prices, performance
# ----------------------------------------------------------------------
@register
class TopSuppliers(SupplierPurchase):
    key = 'supplier_top_suppliers'
    title = _lt("Top Suppliers")
    top = 100
    rank = True

    def domain(self, previous=False):
        return super().domain(previous) + [('partner_id', '!=', False)]


@register
class SupplierOutstandingDocuments(SupplierOutstanding):
    key = 'supplier_supplier_outstanding'
    title = _lt("Supplier Outstanding")


@register
class SupplierPaymentHistory(AccountingMixin, DetailReport):
    """ Payments and other settlements on payable accounts (posted journal items). """
    key = 'supplier_supplier_payment_history'
    title = _lt("Supplier Payment History")
    model = 'account.move.line'
    filters = ('period', 'company', 'branch', 'journal', 'supplier')
    default_order = 'date desc, id desc'
    currency_field = 'company_currency_id'
    fields_spec = (
        ('date', _lt("Date"), 'date', False),
        ('move_name', _lt("Entry"), 'char', False),
        ('journal_id', _lt("Journal"), 'char', False),
        ('partner_id', _lt("Supplier"), 'char', False),
        ('name', _lt("Label"), 'char', False),
        ('debit', _lt("Paid"), 'monetary', True),
        ('credit', _lt("Refunded / Reversed"), 'monetary', True),
    )
    extra_fields = ('move_id',)
    INVOICE_TYPES = ('in_invoice', 'in_refund', 'in_receipt')

    def domain(self, previous=False):
        ctx = self.ctx
        return ([('account_id.account_type', '=', 'liability_payable'), ('parent_state', '=', 'posted'),
                 ('partner_id', '!=', False), ('move_id.move_type', 'not in', self.INVOICE_TYPES)]
                + ctx.company_domain() + ctx.in_domain('journal_ids', 'journal_id') + ctx.in_domain('supplier_ids', 'partner_id')
                + ctx.date_domain('date', is_datetime=False, previous=previous))

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['move_id'][0],
                'views': [[False, 'form']], 'target': 'current'}

    def paid(self, previous=False):
        [(value,)] = self.aml_env(*((self.ctx.prev_from, self.ctx.prev_to) if previous else (self.ctx.date_from, self.ctx.date_to)))._read_group(
            self.domain(previous), [], ['consolidation_balance:sum'])
        return value or 0.0

    def kpis(self):
        env = self.env
        cur, prev = self.paid(), self.paid(previous=True)
        [(suppliers, count)] = env['account.move.line']._read_group(self.domain(), [], ['partner_id:count_distinct', 'move_id:count_distinct'])
        return [
            {'key': 'paid', 'label': env._("Net Paid to Suppliers"), 'unit': 'monetary', 'value': cur, 'previous': prev,
             'growth': growth(cur, prev), 'comparable': True},
            {'key': 'payments', 'label': env._("Payment Entries"), 'unit': 'number', 'value': count, 'comparable': False},
            {'key': 'suppliers', 'label': env._("Suppliers Paid"), 'unit': 'number', 'value': suppliers, 'comparable': False},
        ]

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env = self.env
        ids = [r['id'] for r in result['rows']]
        settles = defaultdict(set)
        if ids:
            for partial in env['account.partial.reconcile'].search_read(
                    ['|', ('debit_move_id', 'in', ids), ('credit_move_id', 'in', ids)], ['debit_move_id', 'credit_move_id']):
                debit, credit = partial['debit_move_id'], partial['credit_move_id']
                if debit[0] in ids:
                    settles[debit[0]].add(credit[1])
                if credit[0] in ids:
                    settles[credit[0]].add(debit[1])
        for row in result['rows']:
            row['bills'] = ', '.join(sorted(name.split(' ')[0] for name in settles.get(row['id'], ())))
        result['columns'].append(column('bills', env._("Settles"), 'char'))
        result['notes'] = [env._("Posted payable journal items other than vendor bills and credit notes, by accounting "
                                 "date: payments, bank statement matches, offsets and write-offs (the \"Paid\" column of "
                                 "Accounts Payable). \"Settles\" lists the documents each payment is matched with.")] \
            + self.currency_note()
        return result


@register
class SupplierProductPurchases(PurchaseMixin, BaseReport):
    key = 'supplier_supplier_wise_product_purchases'
    title = _lt("Supplier-wise Product Purchases")

    def compute(self, offset, limit, order):
        env = self.env
        Report = env['purchase.report']
        domain = self.domain() + [('partner_id', '!=', False), ('product_id', '!=', False)]
        aggs = ['order_id:count_distinct', 'qty_ordered:sum', 'qty_received:sum', 'untaxed_total:sum', 'date_approve:max']
        count = len(Report._read_group(domain, ['partner_id', 'product_id'], ['__count']))
        by_supplier = dict(Report._read_group(domain, ['partner_id'], ['untaxed_total:sum']))
        ranked = sorted(by_supplier, key=lambda p: -(by_supplier[p] or 0.0))
        position = {p: i for i, p in enumerate(ranked)}
        groups = Report._read_group(domain, ['partner_id', 'product_id'], aggs)
        groups.sort(key=lambda g: (position[g[0]], -(g[5] or 0.0)))
        rows, previous_partner = [], None
        for partner, product, orders, qty, received, untaxed, last in groups[offset:offset + limit]:
            rows.append({
                'id': f"{partner.id}-{product.id}", 'group': partner.display_name if partner != previous_partner else '',
                'product': product.display_name, 'orders': orders, 'qty': qty, 'received': received,
                'untaxed': untaxed or 0.0, 'avg': ratio(untaxed, qty),
                'share': ratio(untaxed, by_supplier[partner], 100.0),
                'last': fields.Datetime.to_string(last) if last else None,
                '_drill': self.act_window(f"{partner.display_name} – {product.display_name}", 'purchase.report',
                                          domain + [('partner_id', '=', partner.id), ('product_id', '=', product.id)],
                                          views=('list', 'pivot')),
            })
            previous_partner = partner
        [(total_untaxed, total_qty, total_received)] = Report._read_group(domain, [], ['untaxed_total:sum', 'qty_ordered:sum', 'qty_received:sum'])
        top = ranked[:10]
        return {
            'kpis': [
                {'key': 'suppliers', 'label': env._("Suppliers"), 'unit': 'number', 'value': len(by_supplier), 'comparable': False},
                {'key': 'pairs', 'label': env._("Supplier-Product Pairs"), 'unit': 'number', 'value': count, 'comparable': False},
                {'key': 'untaxed', 'label': env._("Untaxed Purchases"), 'unit': 'monetary', 'value': total_untaxed or 0.0,
                 'comparable': False},
            ],
            'charts': [{
                'key': 'suppliers', 'title': env._("Untaxed purchases by supplier (top 10)"), 'subtitle': self.ctx.period_label,
                'type': 'hbar', 'unit': 'monetary', 'labels': [p.display_name for p in top],
                'datasets': [{'label': env._("Untaxed"), 'data': [by_supplier[p] or 0.0 for p in top], 'slot': 1}],
            }] if top else [],
            'columns': [
                column('group', env._("Supplier"), 'char'),
                column('product', env._("Product"), 'char'),
                column('orders', env._("Orders"), 'integer'),
                column('qty', env._("Qty Ordered"), 'float', total=True),
                column('received', env._("Qty Received"), 'float', total=True),
                column('untaxed', env._("Untaxed"), 'monetary', total=True),
                column('avg', env._("Avg. Net Unit Price"), 'monetary'),
                column('share', env._("Share of Supplier"), 'percent'),
                column('last', env._("Last Order"), 'datetime'),
            ],
            'rows': rows, 'count': count,
            'totals': {'qty': total_qty or 0.0, 'received': total_received or 0.0, 'untaxed': total_untaxed or 0.0},
            'notes': [env._("Confirmed purchase order lines in the period by supplier (largest first), then product. "
                            "Quantities are in each product's unit of measure.")],
        }


@register
class SupplierPriceComparison(BaseReport):
    """ Vendor price lists (product.supplierinfo) compared, with the prices actually paid. """
    key = 'supplier_supplier_price_comparison'
    title = _lt("Supplier Price Comparison")
    required_models = ('product.supplierinfo', 'purchase.report')
    filters = ('company', 'branch', 'supplier', 'product', 'category')
    snapshot = True

    def snapshot_label(self):
        return self.env._("Price lists valid today (%s); prices paid over the last 12 months", self.ctx.fmt_date(self.ctx.today))

    def domain(self):
        ctx = self.ctx
        domain = ['|', ('company_id', '=', False), ('company_id', 'in', ctx.companies.ids),
                  '|', ('date_start', '=', False), ('date_start', '<=', ctx.today),
                  '|', ('date_end', '=', False), ('date_end', '>=', ctx.today)]
        domain += ctx.in_domain('supplier_ids', 'partner_id') + ctx.categ_domain('product_tmpl_id.categ_id')
        if ctx.ids('product_ids'):
            templates = self.env['product.product'].browse(ctx.ids('product_ids')).product_tmpl_id
            domain.append(('product_tmpl_id', 'in', templates.ids))
        return domain

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        Info = env['product.supplierinfo']
        domain = self.domain()
        per_product = Info._read_group(domain, ['product_tmpl_id'], ['partner_id:count_distinct'], order='product_tmpl_id')
        templates = [t for t, _n in per_product[offset:offset + limit]]
        lines = Info.search_read(domain + [('product_tmpl_id', 'in', [t.id for t in templates])],
                                 ['product_tmpl_id', 'product_id', 'partner_id', 'price', 'min_qty', 'delay', 'currency_id',
                                  'uom_id', 'company_id'])
        since = ctx.today - relativedelta(years=1)
        paid = {(t.id, p.id): ratio(untaxed, qty) for t, p, untaxed, qty in env['purchase.report']._read_group(
            [('state', 'not in', PO_EXCLUDED_STATES), ('product_tmpl_id', 'in', [t.id for t in templates]),
             ('date_approve', '>=', ctx.utc_start(since))] + ctx.company_domain(),
            ['product_tmpl_id', 'partner_id'], ['untaxed_total:sum', 'qty_ordered:sum'])}
        currencies = env['res.currency'].browse({l['currency_id'][0] for l in lines if l['currency_id']})
        by_template = defaultdict(list)
        for line in lines:
            currency = currencies.filtered(lambda c: c.id == line['currency_id'][0]) if line['currency_id'] else ctx.currency
            price = currency._convert(line['price'], ctx.currency, ctx.company, ctx.today) if currency != ctx.currency else line['price']
            key = (line['product_tmpl_id'][0], line['partner_id'][0])
            by_template[line['product_tmpl_id'][0]].append({
                'id': line['id'], 'supplier': line['partner_id'][1],
                'variant': line['product_id'][1] if line['product_id'] else '',
                'min_qty': line['min_qty'], 'uom': line['uom_id'][1] if line.get('uom_id') else '',
                'price': price, 'delay': line['delay'], 'paid': paid.get(key),
                '_drill': {'type': 'ir.actions.act_window', 'res_model': 'product.supplierinfo', 'res_id': line['id'],
                           'views': [[False, 'form']], 'target': 'current'},
            })
        rows = []
        for template in templates:
            offers = sorted(by_template[template.id], key=lambda r: (r['price'], r['min_qty']))
            best = offers[0]['price'] if offers else None
            for index, row in enumerate(offers):
                row['group'] = template.display_name if index == 0 else ''
                row['vs_best'] = ratio(row['price'] - best, best, 100.0) if best else None
                row['paid_vs_list'] = ratio((row['paid'] or 0.0) - row['price'], row['price'], 100.0) if row['paid'] is not None and row['price'] else None
                row['best'] = env._("Cheapest") if index == 0 and len(offers) > 1 else ''
                rows.append(row)
        return {
            'kpis': [
                {'key': 'products', 'label': env._("Products on Price Lists"), 'unit': 'number', 'value': len(per_product), 'comparable': False},
                {'key': 'multi', 'label': env._("Products with 2+ Suppliers"), 'unit': 'number',
                 'value': sum(1 for _t, n in per_product if n > 1), 'comparable': False},
                {'key': 'entries', 'label': env._("Price List Entries"), 'unit': 'number', 'value': Info.search_count(domain), 'comparable': False},
            ],
            'columns': [
                column('group', env._("Product"), 'char'),
                column('variant', env._("Variant"), 'char'),
                column('supplier', env._("Supplier"), 'char'),
                column('min_qty', env._("Min. Qty"), 'float'),
                column('uom', env._("Unit"), 'char'),
                column('price', env._("Price List Price"), 'monetary'),
                column('vs_best', env._("vs Cheapest"), 'percent'),
                column('best', '', 'char'),
                column('delay', env._("Lead Time (days)"), 'integer'),
                column('paid', env._("Avg. Paid (12 months)"), 'monetary'),
                column('paid_vs_list', env._("Paid vs Price List"), 'percent'),
            ],
            'rows': rows, 'totals': {}, 'count': len(per_product),
            'notes': [env._("Vendor price list entries valid today, one block per product (paged by product), cheapest "
                            "first; prices converted to the report currency. Avg. paid = untaxed amount / quantity of "
                            "confirmed purchase orders from that supplier over the last 12 months. Min. quantity and "
                            "price are in the price list's unit.")],
        }


@register
class SupplierPerformance(PurchaseMixin, BaseReport):
    key = 'supplier_supplier_performance'
    title = _lt("Supplier Performance")
    filters = ('period', 'company', 'branch', 'warehouse', 'supplier', 'product', 'category', 'buyer')

    def on_time(self, partner_ids):
        """ Odoo's on-time delivery rule (vendor form "On-time Rate"), on the orders of the period:
        received quantity delivered by the promised date / ordered quantity, on lines already partly received. """
        env, ctx = self.env, self.ctx
        if 'stock.move' not in env or 'purchase_line_id' not in env['stock.move']._fields:
            return {}  # purchase_stock not installed
        lines = env['purchase.order.line'].search_fetch([
            ('partner_id', 'in', partner_ids), ('order_id.state', '=', 'purchase'), ('qty_received', '!=', 0),
            ('date_promised', '!=', False), ('product_id.type', '!=', 'service'),
            ('order_id.date_approve', '>=', ctx.utc_start(ctx.date_from)),
            ('order_id.date_approve', '<', ctx.utc_start(ctx.date_to + timedelta(days=1))),
        ] + ctx.company_domain(), ['date_promised', 'partner_id', 'product_uom_qty'])
        on_time = defaultdict(float)
        for move in env['stock.move'].search_fetch([('purchase_line_id', 'in', lines.ids), ('state', '=', 'done')],
                                                   ['purchase_line_id', 'date', 'quantity']):
            if move.date.date() <= move.purchase_line_id.date_promised.date():
                on_time[move.purchase_line_id.id] += move.quantity
        result = defaultdict(lambda: [0.0, 0.0])
        for line in lines:
            result[line.partner_id.id][0] += on_time[line.id]
            result[line.partner_id.id][1] += line.product_uom_qty
        return {pid: ratio(done, ordered, 100.0) for pid, (done, ordered) in result.items()}

    def compute(self, offset, limit, order):
        env = self.env
        Report = env['purchase.report']
        domain = self.domain() + [('partner_id', '!=', False)]
        aggs = ['order_id:count_distinct', 'qty_ordered:sum', 'qty_received:sum', 'qty_billed:sum', 'untaxed_total:sum',
                'delay:avg', 'delay_pass:avg']
        has_arrival = 'days_to_arrival' in Report._fields
        if has_arrival:
            aggs.append('days_to_arrival:avg')
        groups = Report._read_group(domain, ['partner_id'], aggs)
        rates = self.on_time([g[0].id for g in groups])
        rows = []
        for partner, orders, qty, received, billed, untaxed, confirm, expected, *arrival in groups:
            rows.append({
                'id': partner.id, 'group': partner.display_name, 'orders': orders, 'untaxed': untaxed or 0.0,
                'qty': qty or 0.0, 'received': received or 0.0, 'fill': ratio(received, qty, 100.0),
                'billed_pct': ratio(billed, received, 100.0) if received else None,
                'confirm': confirm, 'expected': expected, 'actual': arrival[0] if arrival else None,
                'on_time': rates.get(partner.id),
                '_drill': self.act_window(partner.display_name, 'purchase.report', domain + [('partner_id', '=', partner.id)],
                                          views=('list', 'pivot')),
            })
        effective = sort_rows(rows, order, ('group', 'orders', 'untaxed', 'fill', 'on_time', 'expected', 'actual', 'confirm'),
                              ('untaxed', 'desc'))
        [(t_orders, t_qty, t_received, t_untaxed)] = Report._read_group(domain, [], ['order_id:count_distinct', 'qty_ordered:sum',
                                                                                     'qty_received:sum', 'untaxed_total:sum'])
        rated = [r for r in rows if r['on_time'] is not None]
        columns = [
            column('group', env._("Supplier"), 'char', sortable='group'),
            column('orders', env._("Orders"), 'integer', sortable='orders'),
            column('untaxed', env._("Untaxed"), 'monetary', total=True, sortable='untaxed'),
            column('qty', env._("Qty Ordered"), 'float', total=True),
            column('received', env._("Qty Received"), 'float', total=True),
            column('fill', env._("Received %"), 'percent', sortable='fill'),
            column('on_time', env._("On-time Delivery %"), 'percent', sortable='on_time'),
            column('confirm', env._("Days to Confirm"), 'float', sortable='confirm'),
            column('expected', env._("Promised Lead Time (days)"), 'float', sortable='expected'),
        ]
        if has_arrival:
            columns.append(column('actual', env._("Actual Days to First Receipt"), 'float', sortable='actual'))
        columns.append(column('billed_pct', env._("Billed % of Received"), 'percent'))
        return {
            'kpis': [
                {'key': 'suppliers', 'label': env._("Suppliers"), 'unit': 'number', 'value': len(rows), 'comparable': False},
                {'key': 'fill', 'label': env._("Received % of Ordered"), 'unit': 'percent', 'value': ratio(t_received, t_qty, 100.0),
                 'comparable': False},
                {'key': 'on_time', 'label': env._("Suppliers Fully On Time"), 'unit': 'number',
                 'value': sum(1 for r in rated if r['on_time'] >= 99.995), 'comparable': False},
                {'key': 'orders', 'label': env._("Orders"), 'unit': 'number', 'value': t_orders or 0, 'comparable': False},
            ],
            'charts': [{
                'key': 'on_time', 'title': env._("On-time delivery by supplier"), 'subtitle': self.ctx.period_label,
                'type': 'hbar', 'unit': 'percent', 'labels': [r['group'] for r in rated[:10]],
                'datasets': [{'label': env._("On-time %"), 'data': [r['on_time'] for r in rated[:10]], 'slot': 1}],
            }] if rated else [],
            'columns': columns, 'rows': rows[offset:offset + limit], 'count': len(rows), 'order': effective,
            'totals': {'untaxed': t_untaxed or 0.0, 'qty': t_qty or 0.0, 'received': t_received or 0.0},
            'notes': [env._("Confirmed purchase orders of the period (by confirmation date). On-time delivery uses Odoo's "
                            "own rule (vendor form \"On-time Rate\"): quantity received by the promised date / quantity "
                            "ordered, on lines already partly received. Days to confirm, promised lead time and actual "
                            "days to first receipt are averages over order lines (Purchase Analysis).")],
        }
