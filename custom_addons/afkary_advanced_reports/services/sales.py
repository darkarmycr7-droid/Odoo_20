""" Sales reports.

Main source: sale.report (Odoo's Sales Analysis). Figures equal Sales >
Reporting > Sales with its "Sales Orders" filter: every line not in draft /
quotation sent / cancelled, by order date, amounts consolidated by Odoo in
the active company's currency (so ':sum', never ':sum_currency'). When
pos_sale is installed the model also holds POS order lines; the "Sales
Channel" filter separates them.

Quantities are ordered quantities unless a column says "delivered" or
"invoiced"; "Sales" are orders, not invoices (the Sales Return report is the
exception: it reads posted credit notes).
"""
import pytz

from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio
from .period import tr
from .registry import growth, register

_lt = LazyTranslate(__name__)

SALE_EXCLUDED_STATES = ('draft', 'sent', 'cancel')

DIMENSIONS = {
    'customer': ('partner_id', _lt("Customer"), _lt("No customer")),
    'product': ('product_id', _lt("Product"), _lt("No product")),
    'category': ('categ_id', _lt("Product Category"), _lt("No category")),
    'salesperson': ('user_id', _lt("Salesperson"), _lt("No salesperson")),
    'branch': ('company_id', _lt("Company / Branch"), _lt("Undefined")),
}


def has_margin(env):
    return 'sale.report' in env and 'margin' in env['sale.report']._fields


class SalesReportMixin:
    model = 'sale.report'
    required_models = ('sale.report',)
    filters = ('period', 'company', 'branch', 'channel', 'customer', 'product', 'category', 'salesperson')
    dimension_choices = ()      # selectable "Group by" (comparison / profitability)

    @classmethod
    def _has_pos_lines(cls, env):
        return 'paid' in dict(env['sale.report']._fields['state'].selection)

    @classmethod
    def selection_options(cls, env, name):
        if name == 'channel':
            options = [['all', env._("All channels")], ['sale', env._("Sales orders")]]
            if cls._has_pos_lines(env):
                options.append(['pos', env._("Point of Sale")])
            return options
        if name == 'dimension':
            return [[key, tr(env, DIMENSIONS[key][1])] for key in cls.dimension_choices]
        return []

    def base_domain(self, previous=False, date_from=None, date_to=None, dated=True):
        ctx = self.ctx
        domain = [('state', 'not in', SALE_EXCLUDED_STATES)]
        if ctx.channel == 'sale':
            domain.append(('order_reference', '=like', 'sale.order,%'))
        elif ctx.channel == 'pos':
            domain.append(('order_reference', '=like', 'pos.order,%'))
        domain += ctx.company_domain()
        if dated:
            domain += ctx.date_domain('date', previous=previous, date_from=date_from, date_to=date_to)
        domain += ctx.in_domain('partner_ids', 'partner_id')
        domain += ctx.in_domain('product_ids', 'product_id')
        domain += ctx.in_domain('categ_ids', 'categ_id')
        domain += ctx.in_domain('user_ids', 'user_id')
        return domain

    def domain(self, previous=False):
        return self.base_domain(previous=previous)

    @property
    def dimension(self):
        value = self.ctx.raw.get('dimension')
        return value if value in self.dimension_choices else self.dimension_choices[0]


def sales_measures(env, kpis=('untaxed', 'total', 'orders'), margin=False, delivered=False):
    measures = [
        M('orders', _lt("Orders"), 'order_reference:count_distinct', 'integer', kpi='orders' in kpis),
        M('qty', _lt("Qty Ordered"), 'product_uom_qty:sum', 'float'),
    ]
    if delivered:
        measures.append(M('qty_delivered', _lt("Qty Delivered"), 'qty_delivered:sum', 'float'))
    measures += [
        M('discount', _lt("Discount"), 'discount_amount:sum', kpi='discount' in kpis, higher_is_better=False),
        M('untaxed', _lt("Untaxed"), 'price_subtotal:sum', kpi='untaxed' in kpis),
        M('tax', _lt("Tax"), derive=lambda v: (v.get('total') or 0.0) - (v.get('untaxed') or 0.0)),
        M('total', _lt("Total"), 'price_total:sum', kpi='total' in kpis),
    ]
    if margin and has_margin(env):
        measures += [
            M('margin', _lt("Margin"), 'margin:sum', kpi='margin' in kpis),
            M('margin_pct', _lt("Margin %"), kind='percent',
              derive=lambda v: ratio(v.get('margin'), v.get('untaxed'), 100.0)),
        ]
    measures.append(M('aov', _lt("Avg. Order"), derive=lambda v: ratio(v.get('untaxed'), v.get('orders'))))
    return measures


class GroupedSales(SalesReportMixin, GroupedReport):
    sort_key = 'untaxed'
    drill_views = ('list', 'pivot')

    def get_measures(self):
        return sales_measures(self.env, margin=True, delivered=True)


# ----------------------------------------------------------------------
# By period
# ----------------------------------------------------------------------
class PeriodSales(GroupedSales):
    chronological = True
    group_label = _lt("Period")
    notes = (_lt("Orders = distinct order references. Quantities are ordered quantities, not delivered."),)

    def get_measures(self):
        measures = sales_measures(self.env, kpis=('untaxed', 'total', 'orders', 'discount'))
        measures.insert(1, M('customers', _lt("Customers"), 'partner_id:count_distinct', 'integer', total=False))
        return measures


@register
class DailySales(PeriodSales):
    key = 'sales_daily'
    title = _lt("Daily Sales Report")
    groupby = 'date:day'


@register
class WeeklySales(PeriodSales):
    key = 'sales_weekly'
    title = _lt("Weekly Sales Report")
    groupby = 'date:week'


@register
class MonthlySales(PeriodSales):
    key = 'sales_monthly'
    title = _lt("Monthly Sales Report")
    groupby = 'date:month'


@register
class YearlySales(PeriodSales):
    key = 'sales_yearly'
    title = _lt("Yearly Sales Report")
    groupby = 'date:year'


# ----------------------------------------------------------------------
# By dimension
# ----------------------------------------------------------------------
@register
class CustomerSales(GroupedSales):
    key = 'sales_customer_wise_sales_report'
    title = _lt("Customer-wise Sales Report")
    groupby = 'partner_id'
    group_label = _lt("Customer")
    empty_label = _lt("No customer (walk-in)")
    compare = share = True


@register
class ProductSales(GroupedSales):
    key = 'sales_product_wise_sales_report'
    title = _lt("Product-wise Sales Report")
    groupby = 'product_id'
    group_label = _lt("Product")
    empty_label = _lt("No product")
    compare = share = True


@register
class CategorySales(GroupedSales):
    key = 'sales_category_wise_sales_report'
    title = _lt("Category-wise Sales Report")
    groupby = 'categ_id'
    group_label = _lt("Product Category")
    empty_label = _lt("No category")
    compare = share = True


@register
class SalespersonSales(GroupedSales):
    key = 'sales_salesperson_wise_sales_report'
    title = _lt("Salesperson-wise Sales Report")
    groupby = 'user_id'
    group_label = _lt("Salesperson")
    empty_label = _lt("No salesperson")
    compare = share = True


@register
class BranchSales(GroupedSales):
    key = 'sales_branch_wise_sales_report'
    title = _lt("Branch-wise Sales Report")
    groupby = 'company_id'
    group_label = _lt("Company / Branch")
    compare = share = True
    chart_type = 'hbar'


@register
class TopCustomers(GroupedSales):
    key = 'sales_top_100_customers'
    title = _lt("Top 100 Customers")
    groupby = 'partner_id'
    group_label = _lt("Customer")
    top = 100
    rank = share = True

    def domain(self, previous=False):
        return super().domain(previous) + [('partner_id', '!=', False)]


@register
class TopProducts(GroupedSales):
    key = 'sales_top_100_selling_products'
    title = _lt("Top 100 Selling Products")
    filter_labels = {'dimension': _lt("Rank by")}
    groupby = 'product_id'
    group_label = _lt("Product")
    top = 100
    rank = share = True
    filters = ('period', 'company', 'branch', 'channel', 'dimension', 'customer', 'category', 'salesperson')
    dimension_choices = ('revenue', 'quantity')

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [['revenue', env._("Rank by revenue")], ['quantity', env._("Rank by quantity")]]
        return super().selection_options(env, name)

    @property
    def sort_key(self):
        return 'qty' if self.dimension == 'quantity' else 'untaxed'

    def domain(self, previous=False):
        return super().domain(previous) + [('product_id', '!=', False)]


# ----------------------------------------------------------------------
# Profitability (sales margin, not accounting profit)
# ----------------------------------------------------------------------
@register
class SalesProfitability(GroupedSales):
    key = 'sales_sales_profitability_report'
    title = _lt("Sales Profitability Report")
    filters = ('period', 'company', 'branch', 'channel', 'dimension', 'customer', 'product', 'category', 'salesperson')
    dimension_choices = ('product', 'customer', 'category', 'salesperson', 'branch')
    sort_key = 'margin'
    share = True
    notes = (_lt("Sales margin = untaxed sales minus the product cost recorded on each order line "
                 "(Odoo 'Margin'). It is not accounting profit: see the Profit and Loss Statement for that."),)

    @classmethod
    def missing_models(cls, env):
        missing = super().missing_models(env)
        if not missing and not has_margin(env):
            missing.append('sale_margin')
        return missing

    def get_groupby(self):
        return DIMENSIONS[self.dimension][0]

    def get_group_label(self):
        return tr(self.env, DIMENSIONS[self.dimension][1])

    def format_group(self, value):
        self.empty_label = DIMENSIONS[self.dimension][2]
        return super().format_group(value)

    def get_measures(self):
        return [
            M('qty', _lt("Qty Ordered"), 'product_uom_qty:sum', 'float'),
            M('untaxed', _lt("Untaxed Sales"), 'price_subtotal:sum', kpi=True),
            M('margin', _lt("Margin"), 'margin:sum', kpi=True),
            M('cost', _lt("Cost"), derive=lambda v: (v.get('untaxed') or 0.0) - (v.get('margin') or 0.0)),
            M('margin_pct', _lt("Margin %"), kind='percent', kpi=True,
              derive=lambda v: ratio(v.get('margin'), v.get('untaxed'), 100.0)),
        ]


# ----------------------------------------------------------------------
# Comparison with the previous period
# ----------------------------------------------------------------------
@register
class SalesComparison(GroupedSales):
    key = 'sales_sales_comparison_report'
    title = _lt("Sales Comparison Report")
    filters = ('period', 'company', 'branch', 'channel', 'dimension', 'customer', 'product', 'category', 'salesperson')
    dimension_choices = ('customer', 'product', 'category', 'salesperson', 'branch')

    def get_groupby(self):
        return DIMENSIONS[self.dimension][0]

    def get_group_label(self):
        return tr(self.env, DIMENSIONS[self.dimension][1])

    def format_group(self, value):
        self.empty_label = DIMENSIONS[self.dimension][2]
        return super().format_group(value)

    def compute(self, offset, limit, order):
        env = self.env
        groupby = self.get_groupby()
        aggs = ['price_subtotal:sum', 'order_reference:count_distinct']
        merged = {}
        for period, domain in (('cur', self.domain()), ('prev', self.domain(previous=True))):
            for value, untaxed, orders in self.read_group(domain, [groupby], aggs):
                gid, label = self.format_group(value)
                entry = merged.setdefault(gid, {'id': str(gid), 'group': label, 'value': value,
                                                'current': 0.0, 'previous': 0.0, 'orders': 0, 'prev_orders': 0})
                if period == 'cur':
                    entry['current'], entry['orders'] = untaxed or 0.0, orders or 0
                else:
                    entry['previous'], entry['prev_orders'] = untaxed or 0.0, orders or 0
        for entry in merged.values():
            entry['difference'] = entry['current'] - entry['previous']
            entry['growth'] = growth(entry['current'], entry['previous'])

        sort_key, direction = 'current', 'desc'
        if order and len(order.split()) == 2:
            key, dirn = order.split()
            if key in ('group', 'current', 'previous', 'difference', 'growth', 'orders', 'prev_orders') and dirn in ('asc', 'desc'):
                sort_key, direction = key, dirn
        rows = sorted(merged.values(), key=lambda r: (r[sort_key] is None, r[sort_key] if r[sort_key] is not None else 0),
                      reverse=direction == 'desc')
        if direction == 'desc':  # keep "no growth figure" rows last
            rows = [r for r in rows if r[sort_key] is not None] + [r for r in rows if r[sort_key] is None]
        page = rows[offset:offset + limit]
        for row in page:
            value = row.pop('value')
            row['_drill'] = self.drill_action(row['group'], value)
        for row in rows[offset + limit:] + rows[:offset]:
            row.pop('value', None)

        cur = sum(r['current'] for r in rows)
        prev = sum(r['previous'] for r in rows)
        top = sorted(rows, key=lambda r: -max(r['current'], r['previous']))[:10]
        return {
            'kpis': [
                {'key': 'current', 'label': env._("Untaxed Sales"), 'unit': 'monetary', 'value': cur,
                 'previous': prev, 'growth': growth(cur, prev), 'comparable': True},
                {'key': 'gainers', 'label': env._("Growing"), 'unit': 'number',
                 'value': sum(1 for r in rows if r['difference'] > 0), 'comparable': False},
                {'key': 'decliners', 'label': env._("Declining"), 'unit': 'number',
                 'value': sum(1 for r in rows if r['difference'] < 0), 'comparable': False},
            ],
            'charts': [{
                'key': 'compare', 'title': env._("Current vs previous period (top 10)"),
                'subtitle': f"{self.ctx.date_from} – {self.ctx.date_to} vs {self.ctx.prev_from} – {self.ctx.prev_to}",
                'type': 'hbar', 'unit': 'monetary', 'labels': [r['group'] for r in top],
                'datasets': [
                    {'label': env._("Current period"), 'data': [r['current'] for r in top], 'slot': 1},
                    {'label': env._("Previous period"), 'data': [r['previous'] for r in top], 'slot': 2},
                ],
            }] if top else [],
            'columns': [
                column('group', self.get_group_label(), 'char', sortable='group'),
                column('current', env._("Current Untaxed"), 'monetary', total=True, sortable='current'),
                column('previous', env._("Previous Untaxed"), 'monetary', total=True, sortable='previous'),
                column('difference', env._("Difference"), 'monetary', total=True, sortable='difference'),
                column('growth', env._("Growth"), 'percent', sortable='growth'),
                column('orders', env._("Orders"), 'integer', total=True, sortable='orders'),
                column('prev_orders', env._("Previous Orders"), 'integer', total=True, sortable='prev_orders'),
            ],
            'rows': page,
            'totals': {'current': cur, 'previous': prev, 'difference': cur - prev,
                       'orders': sum(r['orders'] for r in rows), 'prev_orders': sum(r['prev_orders'] for r in rows)},
            'count': len(rows),
            'order': f"{sort_key} {direction}",
            'notes': [env._("Orders are counted per group: an order with several products counts once per product.")]
                     if self.dimension in ('product', 'category') else [],
        }


# ----------------------------------------------------------------------
# Customer behaviour
# ----------------------------------------------------------------------
@register
class SalesCustomerFrequency(GroupedSales):
    key = 'sales_customer_purchase_frequency'
    title = _lt("Customer Purchase Frequency")
    groupby = 'partner_id'
    group_label = _lt("Customer")
    sort_key = 'orders'
    notes = (_lt("Average days between orders = days from first to last order in the period divided by "
                 "(orders - 1)."),)

    def domain(self, previous=False):
        return super().domain(previous) + [('partner_id', '!=', False)]

    def get_measures(self):
        return [
            M('orders', _lt("Orders"), 'order_reference:count_distinct', 'integer', kpi=True),
            M('first', _lt("First Order"), 'date:min', 'datetime', total=False),
            M('last', _lt("Last Order"), 'date:max', 'datetime', total=False),
            M('avg_days', _lt("Avg. Days Between Orders"), kind='float', total=False,
              derive=lambda v: ((v['last'] - v['first']).total_seconds() / 86400 / (v['orders'] - 1))
              if v.get('orders', 0) > 1 and v.get('first') and v.get('last') else None),
            M('untaxed', _lt("Untaxed"), 'price_subtotal:sum', kpi=True),
            M('aov', _lt("Avg. Order"), derive=lambda v: ratio(v.get('untaxed'), v.get('orders'))),
        ]

    def kpis(self, measures, totals, prev_totals):
        kpis = super().kpis(measures, totals, prev_totals)
        [(customers,)] = self.read_group(self.domain(), [], ['partner_id:count_distinct'])
        [(prev_customers,)] = self.read_group(self.domain(previous=True), [], ['partner_id:count_distinct'])
        kpis.append({'key': 'customers', 'label': self.env._("Buying Customers"), 'unit': 'number',
                     'value': customers, 'previous': prev_customers, 'growth': growth(customers, prev_customers),
                     'comparable': True})
        kpis.append({'key': 'per_customer', 'label': self.env._("Orders per Customer"), 'unit': 'float',
                     'value': ratio(totals.get('orders'), customers), 'comparable': False})
        return kpis


@register
class InactiveCustomers(GroupedSales):
    key = 'sales_inactive_customer_report'
    title = _lt("Inactive Customer Report")
    group_label = _lt("Customer")
    filters = ('period', 'company', 'branch', 'channel', 'salesperson')
    notes = (_lt("Customers who bought before the selected period but placed no order during it. "
                 "Lifetime figures cover everything before the period start."),)

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        SaleReport = env['sale.report']
        undated = self.base_domain(dated=False) + [('partner_id', '!=', False)]
        active = {p.id for p, _c in SaleReport._read_group(
            undated + ctx.date_domain('date'), ['partner_id'], ['__count'])}
        history = SaleReport._read_group(
            undated + [('date', '<', ctx.utc_start(ctx.date_from))], ['partner_id'],
            ['date:max', 'order_reference:count_distinct', 'price_subtotal:sum'], order='date:max desc')
        inactive = [g for g in history if g[0].id not in active]

        sort_key, direction = 'last', 'desc'
        if order and len(order.split()) == 2 and order.split()[0] in ('group', 'last', 'orders', 'untaxed', 'days'):
            sort_key, direction = order.split()
        index = {'group': lambda g: g[0].display_name.lower(), 'last': lambda g: g[1], 'days': lambda g: g[1],
                 'orders': lambda g: g[2], 'untaxed': lambda g: g[3] or 0.0}[sort_key]
        reverse = direction == 'desc'
        if sort_key == 'days':
            reverse = not reverse
        inactive.sort(key=index, reverse=reverse)

        rows = []
        for partner, last, orders, untaxed in inactive[offset:offset + limit]:
            local_last = pytz.utc.localize(last).astimezone(ctx.tz).date() if last else None
            rows.append({
                'id': partner.id, 'group': partner.display_name, 'last': last,
                'days': (ctx.today - local_last).days if local_last else None,
                'orders': orders, 'untaxed': untaxed or 0.0,
                '_drill': self.act_window(partner.display_name, 'sale.report',
                                          undated + [('partner_id', '=', partner.id)], views=('list', 'pivot')),
            })
        lost = sum(g[3] or 0.0 for g in inactive)
        return {
            'kpis': [
                {'key': 'inactive', 'label': env._("Inactive Customers"), 'unit': 'number', 'value': len(inactive),
                 'comparable': False, 'higher_is_better': False},
                {'key': 'active', 'label': env._("Active in Period"), 'unit': 'number', 'value': len(active),
                 'comparable': False},
                {'key': 'lifetime', 'label': env._("Lifetime Sales of Inactive Customers"), 'unit': 'monetary',
                 'value': lost, 'comparable': False},
            ],
            'charts': [],
            'columns': [
                column('group', env._("Customer"), 'char', sortable='group'),
                column('last', env._("Last Order"), 'datetime', sortable='last'),
                column('days', env._("Days Since Last Order"), 'integer', sortable='days'),
                column('orders', env._("Lifetime Orders"), 'integer', total=True, sortable='orders'),
                column('untaxed', env._("Lifetime Untaxed Sales"), 'monetary', total=True, sortable='untaxed'),
            ],
            'rows': rows,
            'totals': {'orders': sum(g[2] for g in inactive), 'untaxed': lost},
            'count': len(inactive),
            'order': f"{sort_key} {direction}",
            'notes': [tr(env, n) for n in self.notes],
        }


# ----------------------------------------------------------------------
# Line details
# ----------------------------------------------------------------------
class SalesDetailMixin(SalesReportMixin, DetailReport):
    default_order = 'date desc, id desc'
    filters = ('period', 'company', 'branch', 'channel', 'state', 'customer', 'product', 'category', 'salesperson')

    @classmethod
    def selection_options(cls, env, name):
        if name == 'state':
            excluded = set(SALE_EXCLUDED_STATES)
            return [[k, v] for k, v in env['sale.report']._fields['state']._description_selection(env)
                    if k not in excluded]
        return super().selection_options(env, name)

    def domain(self, previous=False):
        domain = self.base_domain(previous=previous)
        if self.ctx.state:
            domain.append(('state', '=', self.ctx.state))
        return domain

    def converts_currency(self, field):
        return False  # sale.report amounts are already consolidated

    extra_fields = ('order_reference',)

    def record_action(self, rec):
        ref = rec.get('order_reference')  # 'sale.order,12' / 'pos.order,7'
        if not ref or ',' not in ref:
            return None
        model, res_id = ref.split(',')
        return {'type': 'ir.actions.act_window', 'res_model': model, 'res_id': int(res_id),
                'views': [[False, 'form']], 'target': 'current'}


@register
class SalesOrderDetails(SalesDetailMixin):
    key = 'sales_sales_order_details'
    title = _lt("Sales Order Details")
    fields_spec = (
        ('name', _lt("Order"), 'char', False),
        ('date', _lt("Date"), 'datetime', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('product_uom_qty', _lt("Qty Ordered"), 'float', True),
        ('qty_delivered', _lt("Qty Delivered"), 'float', True),
        ('price_unit', _lt("Unit Price"), 'monetary', False),
        ('discount', _lt("Disc. %"), 'float', False),
        ('discount_amount', _lt("Discount"), 'monetary', True),
        ('price_subtotal', _lt("Untaxed"), 'monetary', True),
        ('price_total', _lt("Total"), 'monetary', True),
        ('user_id', _lt("Salesperson"), 'char', False),
        ('company_id', _lt("Company / Branch"), 'char', False),
        ('state', _lt("Status"), 'char', False),
    )
    derived = (
        ('tax', _lt("Tax"), 'monetary', True, lambda r: (r.get('price_total') or 0.0) - (r.get('price_subtotal') or 0.0)),
    )
    kpi_measures = (
        ('price_subtotal', _lt("Untaxed Sales"), 'price_subtotal:sum', 'monetary', True),
        ('orders', _lt("Orders"), 'order_reference:count_distinct', 'integer', True),
        ('lines', _lt("Order Lines"), '__count', 'integer', True),
    )


@register
class SalesDiscount(SalesDetailMixin):
    key = 'sales_sales_discount_report'
    title = _lt("Sales Discount Report")
    default_order = 'discount_amount desc, id desc'
    fields_spec = (
        ('name', _lt("Order"), 'char', False),
        ('date', _lt("Date"), 'datetime', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('product_uom_qty', _lt("Qty"), 'float', True),
        ('price_unit', _lt("Unit Price"), 'monetary', False),
        ('discount', _lt("Disc. %"), 'float', False),
        ('discount_amount', _lt("Discount"), 'monetary', True),
        ('price_subtotal', _lt("Untaxed after Discount"), 'monetary', True),
        ('user_id', _lt("Salesperson"), 'char', False),
        ('company_id', _lt("Company / Branch"), 'char', False),
    )
    kpi_measures = (
        ('discount_amount', _lt("Discounts Given"), 'discount_amount:sum', 'monetary', False),
        ('price_subtotal', _lt("Discounted Sales"), 'price_subtotal:sum', 'monetary', True),
        ('lines', _lt("Discounted Lines"), '__count', 'integer', False),
    )
    notes = (_lt("Lines with a discount. Discount rate = discounts / (untaxed sales + discounts)."),)

    def domain(self, previous=False):
        return super().domain(previous) + [('discount_amount', '!=', 0)]

    def kpis(self):
        kpis = super().kpis()
        values = {k['key']: k['value'] or 0.0 for k in kpis}
        [(all_sales,)] = self.env['sale.report']._read_group(super().domain(), [], ['price_subtotal:sum'])
        gross = (all_sales or 0.0) + values.get('discount_amount', 0.0)
        kpis.append({'key': 'rate', 'label': self.env._("Discount Rate (all sales)"), 'unit': 'percent',
                     'value': ratio(values.get('discount_amount'), gross, 100.0), 'comparable': False})
        return kpis


@register
class SalesReturns(DetailReport):
    """ Posted customer credit notes (account.invoice.report). """
    key = 'sales_sales_return_report'
    title = _lt("Sales Return Report")
    model = 'account.invoice.report'
    required_models = ('account.invoice.report',)
    filters = ('period', 'company', 'branch', 'customer', 'product', 'category', 'salesperson')
    default_order = 'invoice_date desc, id desc'
    currency_field = 'company_currency_id'
    negate = ('quantity', 'price_subtotal', 'price_total')
    fields_spec = (
        ('move_id', _lt("Credit Note"), 'char', False),
        ('invoice_date', _lt("Date"), 'date', False),
        ('partner_id', _lt("Customer"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('quantity', _lt("Qty Returned"), 'float', True),
        ('price_subtotal', _lt("Untaxed Returned"), 'monetary', True),
        ('price_total', _lt("Total Returned"), 'monetary', True),
        ('invoice_user_id', _lt("Salesperson"), 'char', False),
        ('company_id', _lt("Company / Branch"), 'char', False),
    )
    kpi_measures = (
        ('price_subtotal', _lt("Returned (untaxed)"), 'price_subtotal:sum_currency', 'monetary', False),
        ('credit_notes', _lt("Credit Notes"), 'move_id:count_distinct', 'integer', False),
    )
    notes = (_lt("Posted customer credit notes by invoice date (including POS refunds that were invoiced). "
                 "Goods returned without a credit note are not included."),)

    def domain(self, previous=False, move_type='out_refund'):
        ctx = self.ctx
        return ([('move_type', '=', move_type), ('state', '=', 'posted')] + ctx.company_domain()
                + ctx.date_domain('invoice_date', is_datetime=False, previous=previous)
                + ctx.in_domain('partner_ids', 'partner_id') + ctx.in_domain('product_ids', 'product_id')
                + ctx.in_domain('categ_ids', 'product_categ_id') + ctx.in_domain('user_ids', 'invoice_user_id'))

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['move_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('move_id') else None

    def kpis(self):
        kpis = super().kpis()
        returned = next(k['value'] for k in kpis if k['key'] == 'price_subtotal') or 0.0
        [(invoiced,)] = self.env['account.invoice.report']._read_group(
            self.domain(move_type='out_invoice'), [], ['price_subtotal:sum_currency'])
        kpis.append({'key': 'rate', 'label': self.env._("Return Rate (vs invoiced)"), 'unit': 'percent',
                     'value': ratio(returned, invoiced, 100.0), 'comparable': False, 'higher_is_better': False})
        return kpis
