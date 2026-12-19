""" Purchase reports.

Main source: purchase.report (Odoo's Purchase Analysis), with the standard
"Purchase Orders" filter (not draft / RFQ sent / cancelled), dated by the
order confirmation date. Amounts are already consolidated by Odoo in the
active company's currency, so ':sum' (never ':sum_currency').

Purchases are orders, not vendor bills: quantities "received" and "billed"
show how far each order went. Vendor bills, credit notes and payments come
from accounting (Purchase Return, Supplier Payment).
"""
from collections import defaultdict

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio
from .period import tr
from .accounting import PartnerLedger
from .registry import BaseReport, growth, register

_lt = LazyTranslate(__name__)

PO_EXCLUDED_STATES = ('draft', 'sent', 'cancel')


class PurchaseMixin:
    model = 'purchase.report'
    required_models = ('purchase.report',)
    filters = ('period', 'company', 'branch', 'warehouse', 'supplier', 'product', 'category', 'buyer')
    date_field = 'date_approve'

    def base_domain(self, previous=False, dated=True):
        ctx = self.ctx
        domain = [('state', 'not in', PO_EXCLUDED_STATES)] + ctx.company_domain()
        if dated:
            domain += ctx.date_domain(self.date_field, previous=previous)
        domain += ctx.in_domain('warehouse_ids', 'picking_type_id.warehouse_id')
        domain += ctx.in_domain('supplier_ids', 'partner_id') + ctx.in_domain('product_ids', 'product_id')
        domain += ctx.categ_domain('category_id') + ctx.in_domain('user_ids', 'user_id')
        return domain

    def domain(self, previous=False):
        return self.base_domain(previous=previous)


def purchase_measures(kpis=('untaxed', 'total', 'orders')):
    return [
        M('orders', _lt("Orders"), 'order_id:count_distinct', 'integer', kpi='orders' in kpis),
        M('qty', _lt("Qty Ordered"), 'qty_ordered:sum', 'float'),
        M('received', _lt("Qty Received"), 'qty_received:sum', 'float'),
        M('billed', _lt("Qty Billed"), 'qty_billed:sum', 'float'),
        M('untaxed', _lt("Untaxed"), 'untaxed_total:sum', kpi='untaxed' in kpis),
        M('tax', _lt("Tax"), derive=lambda v: (v.get('total') or 0.0) - (v.get('untaxed') or 0.0)),
        M('total', _lt("Total"), 'price_total:sum', kpi='total' in kpis),
        M('aov', _lt("Avg. Order"), derive=lambda v: ratio(v.get('untaxed'), v.get('orders'))),
    ]


class GroupedPurchase(PurchaseMixin, GroupedReport):
    sort_key = 'untaxed'
    notes = (_lt("Confirmed purchase orders by confirmation date (as Purchase > Reporting with the "
                 "\"Purchase Orders\" filter). Quantities are in each product's unit of measure."),)

    def get_measures(self):
        return purchase_measures()


class PeriodPurchase(GroupedPurchase):
    chronological = True
    group_label = _lt("Period")

    def get_measures(self):
        measures = purchase_measures(kpis=('untaxed', 'total', 'orders'))
        measures.insert(1, M('suppliers', _lt("Suppliers"), 'partner_id:count_distinct', 'integer', total=False))
        return measures


@register
class DailyPurchase(PeriodPurchase):
    key = 'purchase_daily_purchase_report'
    title = _lt("Daily Purchase Report")
    groupby = 'date_approve:day'


@register
class MonthlyPurchase(PeriodPurchase):
    key = 'purchase_monthly_purchase_report'
    title = _lt("Monthly Purchase Report")
    groupby = 'date_approve:month'


@register
class SupplierPurchase(GroupedPurchase):
    key = 'purchase_supplier_wise_purchase'
    title = _lt("Supplier-wise Purchase")
    groupby = 'partner_id'
    group_label = _lt("Supplier")
    compare = share = True


@register
class ProductPurchase(GroupedPurchase):
    key = 'purchase_product_wise_purchase'
    title = _lt("Product-wise Purchase")
    groupby = 'product_id'
    group_label = _lt("Product")
    compare = share = True


@register
class BranchPurchase(GroupedPurchase):
    key = 'purchase_purchase_by_branch'
    title = _lt("Purchase by Branch")
    groupby = 'company_id'
    group_label = _lt("Company / Branch")
    compare = share = True


@register
class CategoryPurchase(GroupedPurchase):
    key = 'purchase_purchase_by_product_category'
    title = _lt("Purchase by Product Category")
    groupby = 'category_id'
    group_label = _lt("Product Category")
    empty_label = _lt("No category")
    compare = share = True


@register
class PurchaseTrend(PeriodPurchase):
    key = 'purchase_purchase_trend_analysis'
    title = _lt("Purchase Trend Analysis")
    groupby = 'date_approve:month'
    page_size = 500
    notes = (_lt("Month by month. Change = growth over the previous month; 3-month average smooths "
                 "one-off orders. Months without purchases are shown at zero."),)

    def compute(self, offset, limit, order):
        result = super().compute(0, 500, 'group asc')
        env, ctx = self.env, self.ctx
        # every month of the period, including months without purchases
        by_month = {row['id']: row for row in result['rows']}
        months, cursor = [], ctx.date_from.replace(day=1)
        while cursor <= ctx.date_to:
            months.append(cursor)
            cursor += relativedelta(months=1)
        rows, history = [], []
        measures = self.get_measures()
        for month in months:
            row = by_month.get(str(month))
            if row is None:
                row = {'id': str(month), 'group': self.date_label(month),
                       **{m.key: (0 if m.kind in ('integer', 'float', 'monetary') else None) for m in measures}}
                row['_drill'] = None
            previous = history[-1] if history else None
            row['change'] = growth(row['untaxed'], previous) if previous is not None else None
            history.append(row['untaxed'] or 0.0)
            window = history[-3:]
            row['ma3'] = sum(window) / len(window)
            rows.append(row)
        position = next(i for i, c in enumerate(result['columns']) if c['key'] == 'untaxed') + 1
        result['columns'][position:position] = [column('change', env._("Change vs Previous Month"), 'percent'),
                                                column('ma3', env._("3-month Average"), 'monetary')]
        for col in result['columns']:
            col['sortable'] = None
        result['rows'] = rows if (order or 'group asc') != 'group desc' else rows[::-1]
        result['count'] = len(rows)
        result['order'] = None
        result['charts'] = [{
            'key': 'trend', 'title': env._("Untaxed purchases per month"), 'subtitle': ctx.period_label,
            'type': 'line', 'unit': 'monetary', 'labels': [r['group'] for r in rows],
            'datasets': [{'label': env._("Untaxed"), 'data': [r['untaxed'] for r in rows], 'slot': 1},
                         {'label': env._("3-month average"), 'data': [r['ma3'] for r in rows], 'slot': 2}],
        }] if rows else []
        return result


@register
class PurchaseOrderDetails(PurchaseMixin, DetailReport):
    key = 'purchase_purchase_order_details'
    title = _lt("Purchase Order Details")
    filters = ('period', 'company', 'branch', 'warehouse', 'state', 'supplier', 'product', 'category', 'buyer')
    default_order = 'date_approve desc, id desc'
    fields_spec = (
        ('order_id', _lt("Order"), 'char', False),
        ('date_approve', _lt("Confirmed"), 'datetime', False),
        ('partner_id', _lt("Supplier"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('qty_ordered', _lt("Qty Ordered"), 'float', True),
        ('qty_received', _lt("Qty Received"), 'float', True),
        ('qty_billed', _lt("Qty Billed"), 'float', True),
        ('untaxed_total', _lt("Untaxed"), 'monetary', True),
        ('price_total', _lt("Total"), 'monetary', True),
        ('user_id', _lt("Buyer"), 'char', False),
        ('company_id', _lt("Company / Branch"), 'char', False),
        ('state', _lt("Status"), 'char', False),
    )
    kpi_measures = (
        ('untaxed_total', _lt("Untaxed Purchases"), 'untaxed_total:sum', 'monetary', True),
        ('orders', _lt("Orders"), 'order_id:count_distinct', 'integer', True),
        ('lines', _lt("Order Lines"), '__count', 'integer', True),
    )

    @classmethod
    def selection_options(cls, env, name):
        if name == 'state':
            return [[k, v] for k, v in env['purchase.report']._fields['state']._description_selection(env)
                    if k not in PO_EXCLUDED_STATES]
        return []

    def domain(self, previous=False):
        domain = self.base_domain(previous=previous)
        if self.ctx.state:
            domain.append(('state', '=', self.ctx.state))
        return domain

    def converts_currency(self, field):
        return False

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'res_id': rec['order_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('order_id') else None

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        labels = dict(self.env['purchase.report']._fields['state']._description_selection(self.env))
        for row in result['rows']:
            row['state'] = labels.get(row['state'], row['state'])
        return result


@register
class PendingPurchaseOrders(BaseReport):
    """ Confirmed order lines of goods not fully received yet (current position). """
    key = 'purchase_pending_purchase_orders'
    title = _lt("Pending Purchase Orders")
    required_models = ('purchase.order.line',)
    filters = ('company', 'branch', 'warehouse', 'supplier', 'product', 'category', 'buyer')
    snapshot = True

    def domain(self):
        ctx = self.ctx
        return ([('order_id.state', '=', 'purchase'), ('display_type', '=', False), ('product_id.type', '=', 'consu')]
                + ctx.company_domain() + ctx.in_domain('warehouse_ids', 'order_id.picking_type_id.warehouse_id')
                + ctx.in_domain('supplier_ids', 'partner_id') + ctx.in_domain('product_ids', 'product_id')
                + ctx.categ_domain('product_id.categ_id') + ctx.in_domain('user_ids', 'order_id.user_id'))

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        lines = env['purchase.order.line'].search(self.domain())
        lines = lines.filtered(lambda l: l.uom_id.compare(l.qty_received, l.product_qty) < 0)
        rows = []
        now = fields.Datetime.now()
        for line in lines:
            pending = line.product_qty - line.qty_received
            po = line.order_id
            value = line.price_subtotal * pending / line.product_qty if line.product_qty else 0.0
            value = po.currency_id._convert(value, ctx.currency, ctx.company, ctx.today)
            expected = line.date_planned
            rows.append({
                'id': line.id, 'order': po.name, 'group': line.product_id.display_name,
                'supplier': po.partner_id.display_name, 'confirmed': fields.Datetime.to_string(po.date_approve) if po.date_approve else None,
                'expected': fields.Datetime.to_string(expected) if expected else None,
                'days_late': (ctx.today - ctx.local_date(expected)).days if expected and expected < now else 0,
                'ordered': line.product_qty, 'received': line.qty_received, 'pending': pending,
                'billed': line.qty_invoiced, 'value': value, 'uom': line.uom_id.name,
                '_drill': {'type': 'ir.actions.act_window', 'res_model': 'purchase.order', 'res_id': po.id,
                           'views': [[False, 'form']], 'target': 'current'},
            })
        key, direction = 'expected', 'asc'
        if order and len(order.split()) == 2 and order.split()[0] in (
                'order', 'group', 'supplier', 'expected', 'days_late', 'pending', 'value') and order.split()[1] in ('asc', 'desc'):
            key, direction = order.split()
        present = sorted([r for r in rows if r[key] is not None],
                         key=lambda r: r[key].lower() if isinstance(r[key], str) and key not in ('expected',) else r[key],
                         reverse=direction == 'desc')
        rows_sorted = present + [r for r in rows if r[key] is None]
        late = [r for r in rows if r['days_late'] > 0]
        total_value = sum(r['value'] for r in rows)
        return {
            'kpis': [
                {'key': 'orders', 'label': env._("Orders Awaiting Goods"), 'unit': 'number',
                 'value': len(lines.order_id), 'comparable': False},
                {'key': 'value', 'label': env._("Value Still to Receive"), 'unit': 'monetary', 'value': total_value,
                 'comparable': False},
                {'key': 'late', 'label': env._("Late Lines"), 'unit': 'number', 'value': len(late),
                 'comparable': False, 'higher_is_better': False},
            ],
            'columns': [
                column('order', env._("Order"), 'char', sortable='order'),
                column('supplier', env._("Supplier"), 'char', sortable='supplier'),
                column('group', env._("Product"), 'char', sortable='group'),
                column('confirmed', env._("Confirmed"), 'datetime'),
                column('expected', env._("Expected"), 'datetime', sortable='expected'),
                column('days_late', env._("Days Late"), 'integer', sortable='days_late'),
                column('ordered', env._("Ordered"), 'float', total=True),
                column('received', env._("Received"), 'float', total=True),
                column('pending', env._("To Receive"), 'float', total=True, sortable='pending'),
                column('billed', env._("Billed"), 'float', total=True),
                column('uom', env._("Unit"), 'char'),
                column('value', env._("Value to Receive (untaxed)"), 'monetary', total=True, sortable='value'),
            ],
            'rows': rows_sorted[offset:offset + limit],
            'totals': {k: sum(r[k] for r in rows) for k in ('ordered', 'received', 'pending', 'billed', 'value')},
            'count': len(rows),
            'order': f"{key} {direction}",
            'notes': [env._("Confirmed purchase order lines of goods whose received quantity is below the ordered "
                            "quantity, whatever the order date. Value = untaxed line amount for the quantity not "
                            "received yet.")],
        }


@register
class PurchasePriceComparison(PurchaseMixin, BaseReport):
    key = 'purchase_purchase_price_comparison'
    title = _lt("Purchase Price Comparison")
    filters = ('period', 'company', 'branch', 'dimension', 'supplier', 'product', 'category')
    filter_labels = {'dimension': _lt("Products")}

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [['all', env._("All purchased products")], ['multi', env._("Bought from 2+ suppliers")]]
        return []

    def compute(self, offset, limit, order):
        env = self.env
        Report = env['purchase.report']
        domain = self.domain() + [('product_id', '!=', False)]
        per_product = Report._read_group(domain, ['product_id'], ['partner_id:count_distinct'], order='product_id')
        if self.ctx.raw.get('dimension') == 'multi':
            per_product = [g for g in per_product if g[1] > 1]
        page_products = [p for p, _n in per_product[offset:offset + limit]]
        groups = Report._read_group(
            domain + [('product_id', 'in', [p.id for p in page_products])], ['product_id', 'partner_id'],
            ['qty_ordered:sum', 'untaxed_total:sum', 'price_average:min', 'price_average:max',
             'order_id:count_distinct', 'date_approve:max']) if page_products else []
        by_product = defaultdict(list)
        for product, partner, qty, untaxed, low, high, orders, last in groups:
            by_product[product].append({
                'id': f"{product.id}-{partner.id}", 'group': product.display_name, 'supplier': partner.display_name,
                'orders': orders, 'qty': qty, 'untaxed': untaxed or 0.0, 'avg': ratio(untaxed, qty),
                'min': low, 'max': high, 'last': fields.Datetime.to_string(last) if last else None,
                '_drill': self.act_window(f"{product.display_name} – {partner.display_name}", 'purchase.report',
                                          domain + [('product_id', '=', product.id), ('partner_id', '=', partner.id)],
                                          views=('list', 'pivot')),
            })
        rows = []
        for product in page_products:
            suppliers = sorted(by_product[product], key=lambda r: (r['avg'] is None, r['avg'] or 0.0))
            best = next((r['avg'] for r in suppliers if r['avg']), None)
            for index, row in enumerate(suppliers):
                row['vs_best'] = ratio((row['avg'] or 0.0) - best, best, 100.0) if best and row['avg'] is not None else None
                row['best'] = env._("Best price") if index == 0 and len(suppliers) > 1 else ''
                if index:
                    row['group'] = ''  # product shown once per block
                rows.append(row)
        return {
            'kpis': [
                {'key': 'products', 'label': env._("Products Compared"), 'unit': 'number', 'value': len(per_product), 'comparable': False},
                {'key': 'multi', 'label': env._("Products with 2+ Suppliers"), 'unit': 'number',
                 'value': sum(1 for g in per_product if g[1] > 1), 'comparable': False},
            ],
            'columns': [
                column('group', env._("Product"), 'char'),
                column('supplier', env._("Supplier"), 'char'),
                column('orders', env._("Orders"), 'integer'),
                column('qty', env._("Qty Bought"), 'float'),
                column('avg', env._("Avg. Net Unit Price"), 'monetary'),
                column('min', env._("Lowest Unit Price"), 'monetary'),
                column('max', env._("Highest Unit Price"), 'monetary'),
                column('vs_best', env._("vs Best Supplier"), 'percent'),
                column('best', '', 'char'),
                column('last', env._("Last Order"), 'datetime'),
            ],
            'rows': rows, 'totals': {}, 'count': len(per_product),
            'notes': [env._("One block per product (paged by product), suppliers from cheapest to most expensive. "
                            "Avg. net unit price = untaxed amount / quantity (after discounts); lowest and highest are "
                            "order-line unit prices before discount. Prices in the report currency.")],
        }


@register
class PurchaseReturns(DetailReport):
    """ Posted vendor credit notes (account.invoice.report). """
    key = 'purchase_purchase_return_report'
    title = _lt("Purchase Return Report")
    model = 'account.invoice.report'
    required_models = ('account.invoice.report',)
    filters = ('period', 'company', 'branch', 'supplier', 'product', 'category')
    default_order = 'invoice_date desc, id desc'
    currency_field = 'company_currency_id'
    fields_spec = (
        ('move_id', _lt("Vendor Credit Note"), 'char', False),
        ('invoice_date', _lt("Date"), 'date', False),
        ('partner_id', _lt("Supplier"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('quantity', _lt("Qty Returned"), 'float', True),
        ('price_subtotal', _lt("Untaxed Credited"), 'monetary', True),
        ('price_total', _lt("Total Credited"), 'monetary', True),
        ('company_id', _lt("Company / Branch"), 'char', False),
    )
    kpi_measures = (
        ('price_subtotal', _lt("Credited (untaxed)"), 'price_subtotal:sum_currency', 'monetary', True),
        ('credit_notes', _lt("Vendor Credit Notes"), 'move_id:count_distinct', 'integer', True),
    )

    def domain(self, previous=False, move_type='in_refund'):
        ctx = self.ctx
        return ([('move_type', '=', move_type), ('state', '=', 'posted')] + ctx.company_domain()
                + ctx.date_domain('invoice_date', is_datetime=False, previous=previous)
                + ctx.in_domain('supplier_ids', 'partner_id') + ctx.in_domain('product_ids', 'product_id')
                + ctx.categ_domain('product_categ_id'))

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': rec['move_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('move_id') else None

    def kpis(self):
        kpis = super().kpis()
        credited = next(k['value'] for k in kpis if k['key'] == 'price_subtotal') or 0.0
        [(billed,)] = self.env['account.invoice.report']._read_group(
            self.domain(move_type='in_invoice'), [], ['price_subtotal:sum_currency'])
        kpis.append({'key': 'rate', 'label': self.env._("Credited vs Billed"), 'unit': 'percent',
                     'value': ratio(credited, -(billed or 0.0), 100.0), 'comparable': False, 'higher_is_better': False})
        if 'stock.move' in self.env:
            ctx = self.ctx
            [(qty, moves)] = self.env['stock.move']._read_group(
                [('state', '=', 'done'), ('location_dest_id.usage', '=', 'supplier')] + ctx.company_domain()
                + ctx.date_domain('date') + ctx.in_domain('product_ids', 'product_id')
                + ctx.categ_domain('product_id.categ_id') + ctx.in_domain('supplier_ids', 'picking_id.partner_id'),
                [], ['product_qty:sum', 'picking_id:count_distinct'])
            kpis.append({'key': 'returned_goods', 'label': self.env._("Units Shipped Back to Suppliers"), 'unit': 'float',
                         'value': qty or 0.0, 'comparable': False})
        return kpis

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] = [self.env._(
            "Rows: posted vendor credit notes by date (financial returns). \"Units shipped back\" counts the goods "
            "physically returned to suppliers in the period (done stock moves to a vendor location), which may be "
            "credited later or not at all.")]
        return result


@register
class SupplierPayments(PartnerLedger):
    """ Supplier ledger on payable accounts (same engine as Accounts Payable): start, billed, credited, paid, end. """
    key = 'purchase_supplier_payment_report'
    title = _lt("Supplier Payment Report")
    account_type = 'liability_payable'
    invoice_type, refund_type = 'in_invoice', 'in_refund'
    partner_filter = 'supplier_ids'
    filters = ('period', 'company', 'branch', 'supplier')
    labels = {'group': _lt("Supplier"), 'opening': _lt("Owed at Start"), 'invoiced': _lt("Billed"),
              'settled': _lt("Paid"), 'closing': _lt("Owed at End")}
