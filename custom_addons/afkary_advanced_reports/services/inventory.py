""" Inventory reports.

Sources (Odoo 20, no valuation-layer table):
* stock.quant  - what is on hand now, per product / location / lot. Only
  internal locations count as stock (same as Inventory > Reporting > Stock).
* stock.move   - done moves are the movement history; ``value`` is the move's
  valuation in its company currency (negative for goods leaving stock).
* product.product ``total_value`` / ``qty_available`` with ``to_date`` - the
  valuation Odoo computes for a date (standard, AVCO or FIFO per category).

Stock values are confidential costs: they are only shown to Inventory
administrators and accounting users (see ``can_see_value``). Quantities add
units of different products together; totals are indicative when the products
use different units of measure.
"""
from collections import defaultdict
from datetime import timedelta

from odoo import fields
from odoo.tools.translate import LazyTranslate

from .generic import DetailReport, GroupedReport, M, column, ratio, sum_by_company
from .period import tr
from .registry import BaseReport, growth, register

_lt = LazyTranslate(__name__)

WINDOWS = ('90', '30', '60', '180', '365')
AGE_BUCKETS = ((0, 30), (31, 60), (61, 90), (91, 180), (181, 365), (366, None))


def can_see_value(env):
    """ Costs and stock values: Inventory administrators and accounting users. """
    user = env.user
    if user.has_group('stock.group_stock_manager'):
        return True
    group = env.ref('account.group_account_readonly', raise_if_not_found=False)
    return bool(group and group in user.all_group_ids)


VALUE_HIDDEN = _lt("Stock values are hidden: they require the Inventory Administrator role or accounting access.")


class StockMixin:
    required_models = ('stock.quant', 'stock.move')
    filters = ('company', 'branch', 'warehouse', 'product', 'category')
    snapshot = True

    @property
    def show_value(self):
        return 'value' in self.env['stock.quant']._fields and can_see_value(self.env)

    def value_notes(self):
        return [] if self.show_value else [tr(self.env, VALUE_HIDDEN)]

    def quant_domain(self):
        ctx = self.ctx
        return ([('location_id.usage', '=', 'internal')] + ctx.company_domain()
                + ctx.in_domain('warehouse_ids', 'location_id.warehouse_id')
                + ctx.in_domain('product_ids', 'product_id') + ctx.categ_domain('product_id.categ_id'))

    def quant_values(self, domain, groupby):
        """ {group key tuple: stock value in report currency}. """
        if not self.show_value:
            return {}
        return sum_by_company(self.ctx, 'stock.quant', domain, groupby, 'value:sum', valued=True)

    def product_env(self, **context):
        """ product.product in the selected companies (and warehouses), for computed quantities. """
        env = self.ctx.company_env
        warehouses = self.ctx.ids('warehouse_ids')
        if warehouses:
            context['warehouse_id'] = warehouses
        return env['product.product'].with_context(**context)

    def product_domain(self):
        ctx = self.ctx
        return ([('is_storable', '=', True)] + ctx.in_domain('product_ids', 'id') + ctx.categ_domain('categ_id')
                + ['|', ('company_id', '=', False), ('company_id', 'in', ctx.companies.ids)])

    def done_moves_domain(self):
        """ Done moves touching the selected companies / warehouses / products. """
        ctx = self.ctx
        domain = [('state', '=', 'done')] + ctx.company_domain()
        warehouses = ctx.ids('warehouse_ids')
        if warehouses:
            domain += ['|', ('location_id.warehouse_id', 'in', warehouses), ('location_dest_id.warehouse_id', 'in', warehouses)]
        return domain + ctx.in_domain('product_ids', 'product_id') + ctx.categ_domain('product_id.categ_id')

    def product_drill(self, product_id, name):
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': 'product.product', 'res_id': product_id,
                'views': [[False, 'form']], 'target': 'current'}

    def window_days(self):
        value = self.ctx.raw.get('window')
        return int(value) if value in WINDOWS else int(WINDOWS[0])

    @classmethod
    def selection_options(cls, env, name):
        if name == 'window':
            return [[w, env._("Last %s days", w)] for w in WINDOWS]
        return []

    def paged(self, rows, offset, limit, order, default, keys):
        """ Sort python rows by a whitelisted key, then page. Returns (page, effective order). """
        key, direction = default.split()
        if order and len(order.split()) == 2:
            k, d = order.split()
            if k in keys and d in ('asc', 'desc'):
                key, direction = k, d
        present = [r for r in rows if r.get(key) is not None]
        missing = [r for r in rows if r.get(key) is None]
        present.sort(key=lambda r: r[key].lower() if isinstance(r[key], str) else r[key], reverse=direction == 'desc')
        return (present + missing)[offset:offset + limit], f"{key} {direction}"


def negative_note(env, products):
    if not products:
        return []
    names = ', '.join(p.display_name for p in products[:5]) + (' …' if len(products) > 5 else '')
    return [env._("%(count)s product(s) had negative stock at one of the dates (goods delivered before they were "
                  "received), so their quantity and value are negative, exactly as Odoo computes them: %(names)s",
                  count=len(products), names=names)]


def qty_note(env):
    return env._("Quantities are in each product's own unit of measure; totals add different units together.")


# ----------------------------------------------------------------------
# Stock on hand
# ----------------------------------------------------------------------
@register
class CurrentStock(StockMixin, DetailReport):
    key = 'inventory_current_stock_report'
    title = _lt("Current Stock Report")
    model = 'stock.quant'
    default_order = 'product_id, location_id, id'
    fields_spec = (
        ('product_id', _lt("Product"), 'char', False),
        ('location_id', _lt("Location"), 'char', False),
        ('lot_id', _lt("Lot / Serial"), 'char', False),
        ('quantity', _lt("On Hand"), 'float', True),
        ('reserved_quantity', _lt("Reserved"), 'float', True),
        ('in_date', _lt("Received"), 'datetime', False),
    )
    derived = (
        ('available', _lt("Available"), 'float', True,
         lambda r: (r.get('quantity') or 0.0) - (r.get('reserved_quantity') or 0.0)),
    )
    extra_fields = ('company_id',)

    def domain(self, previous=False):
        return self.quant_domain()

    def record_action(self, rec):
        return self.product_drill(rec['product_id'][0], rec['product_id'][1]) if rec.get('product_id') else None

    def kpis(self):
        domain = self.domain()
        [(products, qty, reserved)] = self.env['stock.quant']._read_group(
            domain, [], ['product_id:count_distinct', 'quantity:sum', 'reserved_quantity:sum'])
        kpis = [
            {'key': 'products', 'label': self.env._("Products in Stock"), 'unit': 'number', 'value': products, 'comparable': False},
            {'key': 'qty', 'label': self.env._("Units on Hand"), 'unit': 'float', 'value': qty or 0.0, 'comparable': False},
            {'key': 'available', 'label': self.env._("Units Available"), 'unit': 'float',
             'value': (qty or 0.0) - (reserved or 0.0), 'comparable': False},
        ]
        if self.show_value:
            kpis.append({'key': 'value', 'label': self.env._("Stock Value"), 'unit': 'monetary',
                         'value': self.quant_values(domain, []).get((), 0.0), 'comparable': False})
        return kpis

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        if self.show_value:
            quants = self.env['stock.quant'].browse([row['id'] for row in result['rows']])
            values = {}
            for company, company_quants in quants.grouped('company_id').items():
                for quant in company_quants.with_company(company):
                    values[quant.id] = self.ctx.to_currency(quant.value, company)
            for row in result['rows']:
                row['value'] = values.get(row['id'], 0.0)
            result['columns'].append(column('value', self.env._("Value"), 'monetary', total=True))
            result['totals']['value'] = self.quant_values(self.domain(), []).get((), 0.0)
        result['notes'] = self.value_notes() + [qty_note(self.env)]
        return result


class QuantGrouped(StockMixin, GroupedReport):
    model = 'stock.quant'
    sort_key = 'qty'

    def domain(self, previous=False):
        return self.quant_domain()

    def get_measures(self):
        return [
            M('qty', _lt("On Hand"), 'quantity:sum', 'float', kpi=True),
            M('reserved', _lt("Reserved"), 'reserved_quantity:sum', 'float'),
            M('available', _lt("Available"), kind='float', kpi=True,
              derive=lambda v: (v.get('qty') or 0.0) - (v.get('reserved') or 0.0)),
        ]

    def kpis(self, measures, totals, prev_totals):
        kpis = [dict(k, comparable=False, previous=None, growth=None) for k in super().kpis(measures, totals, prev_totals)]
        if self.show_value:
            kpis.append({'key': 'value', 'label': self.env._("Stock Value"), 'unit': 'monetary',
                         'value': self.quant_values(self.domain(), []).get((), 0.0), 'comparable': False})
        return kpis

    def add_values(self, result):
        if not self.show_value:
            result['notes'] = self.value_notes() + result['notes']
            return result
        groupby = self.get_groupby()
        ids = [int(row['id']) for row in result['rows'] if row['id'] not in ('False', '')]
        field = self.group_field
        domain = self.domain() + ([(field, 'in', ids)] if ids else [])
        values = {(k[0].id if hasattr(k[0], '_name') else k[0]): v
                  for k, v in self.quant_values(domain, [groupby]).items()}
        for row in result['rows']:
            row['value'] = values.get(int(row['id']) if row['id'] not in ('False', '') else False, 0.0)
        result['columns'].append(column('value', self.env._("Value"), 'monetary', total=True))
        result['totals']['value'] = self.quant_values(self.domain(), []).get((), 0.0)
        return result

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'].append(qty_note(self.env))
        return self.add_values(result)


@register
class ProductStock(QuantGrouped):
    key = 'inventory_product_wise_stock'
    title = _lt("Product-wise Stock")
    groupby = 'product_id'
    group_label = _lt("Product")

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        ids = [int(row['id']) for row in result['rows'] if row['id'] not in ('False', '')]
        products = self.product_env().browse(ids)
        incoming = {p.id: (p.incoming_qty, p.outgoing_qty, p.virtual_available) for p in products}
        for row in result['rows']:
            inc, out, forecast = incoming.get(int(row['id']) if row['id'] != 'False' else 0, (0.0, 0.0, 0.0))
            row.update(incoming=inc, outgoing=out, forecast=forecast)
            row['_drill'] = self.product_drill(int(row['id']), row['group']) if row['id'] != 'False' else None
        position = next(i for i, c in enumerate(result['columns']) if c['key'] == 'available') + 1
        result['columns'][position:position] = [
            column('incoming', self.env._("Incoming"), 'float'),
            column('outgoing', self.env._("Outgoing"), 'float'),
            column('forecast', self.env._("Forecast"), 'float'),
        ]
        return result


@register
class WarehouseStock(QuantGrouped):
    key = 'inventory_warehouse_wise_stock'
    title = _lt("Warehouse-wise Stock")
    groupby = 'location_id.warehouse_id'
    group_label = _lt("Warehouse")
    empty_label = _lt("Outside any warehouse")
    share = True

    def get_measures(self):
        return [M('products', _lt("Products"), 'product_id:count_distinct', 'integer', total=False)] + super().get_measures()


# ----------------------------------------------------------------------
# Valuation (as of the period end)
# ----------------------------------------------------------------------
class ProductValuation:
    """ Per-product quantity and value at a date, as computed by stock_account. """

    def valuation_at(self, day, product_ids):
        products = self.product_env(to_date=fields.Datetime.to_string(self.ctx.end_datetime(day))).browse(product_ids)
        products = products._with_valuation_context() if hasattr(products, '_with_valuation_context') else products
        result = {}
        for product in products:
            result[product.id] = (product.qty_available, product.total_value)
        return result

    def moved_products(self, until):
        """ Products with a done move in the selected companies up to ``until`` (the only ones that can hold value). """
        domain = self.done_moves_domain() + [('date', '<=', self.ctx.end_datetime(until)),
                                             ('product_id.is_storable', '=', True)]
        return [product.id for product, in self.env['stock.move']._read_group(domain, ['product_id'])]


@register
class StockValuation(StockMixin, ProductValuation, BaseReport):
    key = 'inventory_stock_valuation'
    title = _lt("Stock Valuation")
    filters = ('period', 'company', 'branch', 'warehouse', 'product', 'category', 'dimension')
    filter_labels = {'dimension': _lt("Group by")}
    snapshot = False
    required_models = ('stock.quant', 'stock.move')

    @classmethod
    def missing_models(cls, env):
        missing = super().missing_models(env)
        if not missing and 'total_value' not in env['product.product']._fields:
            missing.append('stock_account')
        return missing

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [['product', env._("Product")], ['category', env._("Product Category")]]
        return []

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        if not self.show_value:
            return {'notes': [tr(env, VALUE_HIDDEN)]}
        ids = sorted(set(self.moved_products(ctx.date_to)))
        current = self.valuation_at(ctx.date_to, ids)
        previous = self.valuation_at(ctx.prev_to, ids)
        products = env['product.product'].with_context(active_test=False).browse(ids)
        self.negative = [p for p in products if (current.get(p.id, (0, 0))[0] < 0 or previous.get(p.id, (0, 0))[0] < 0)]
        by_category = self.ctx.raw.get('dimension') == 'category'
        groups = {}
        for product in products:
            qty, value = current.get(product.id, (0.0, 0.0))
            prev_qty, prev_value = previous.get(product.id, (0.0, 0.0))
            if not (qty or value or prev_qty or prev_value):
                continue
            if by_category:
                key, label = product.categ_id.id, product.categ_id.display_name
            else:
                key, label = product.id, product.display_name
            row = groups.setdefault(key, {'id': key, 'group': label, 'qty': 0.0, 'value': 0.0, 'previous': 0.0,
                                          'products': 0, 'cost_method': '', 'category': product.categ_id.display_name})
            row['qty'] += qty
            row['value'] += value
            row['previous'] += prev_value
            row['products'] += 1
            if not by_category:
                row['cost_method'] = dict(product._fields['cost_method']._description_selection(env)).get(
                    product.cost_method, '') if 'cost_method' in product._fields else ''
                row['_drill'] = self.product_drill(product.id, label)
        rows = list(groups.values())
        for row in rows:
            row['avg_cost'] = ratio(row['value'], row['qty']) if not by_category else None
            row['change'] = row['value'] - row['previous']
            row['growth'] = growth(row['value'], row['previous'])
        total = sum(r['value'] for r in rows)
        prev_total = sum(r['previous'] for r in rows)
        for row in rows:
            row['share'] = ratio(row['value'], total, 100.0)
        page, effective = self.paged(rows, offset, limit, order, 'value desc',
                                     ('group', 'qty', 'value', 'previous', 'change', 'avg_cost', 'products'))
        columns = [column('group', env._("Product Category") if by_category else env._("Product"), 'char', sortable='group')]
        if by_category:
            columns.append(column('products', env._("Products"), 'integer', total=True, sortable='products'))
        else:
            columns += [column('category', env._("Category"), 'char'),
                        column('cost_method', env._("Costing Method"), 'char')]
        columns += [column('qty', env._("Quantity"), 'float', total=True, sortable='qty')]
        if not by_category:
            columns.append(column('avg_cost', env._("Unit Value"), 'monetary', sortable='avg_cost'))
        columns += [
            column('value', env._("Value at %s", ctx.fmt_date(ctx.date_to)), 'monetary', total=True, sortable='value'),
            column('previous', env._("Value at %s", ctx.fmt_date(ctx.prev_to)), 'monetary', total=True, sortable='previous'),
            column('change', env._("Change"), 'monetary', total=True, sortable='change'),
            column('share', env._("Share"), 'percent'),
        ]
        top = sorted(rows, key=lambda r: -r['value'])[:10]
        return {
            'kpis': [
                {'key': 'value', 'label': env._("Stock Value"), 'unit': 'monetary', 'value': total,
                 'previous': prev_total, 'growth': growth(total, prev_total), 'comparable': True},
                {'key': 'qty', 'label': env._("Units Valued"), 'unit': 'float',
                 'value': sum(r['qty'] for r in rows), 'comparable': False},
                {'key': 'products', 'label': env._("Products Valued"), 'unit': 'number',
                 'value': sum(r['products'] for r in rows), 'comparable': False},
            ],
            'charts': [{
                'key': 'value', 'title': env._("Value by %s (top 10)", columns[0]['label'].lower()),
                'subtitle': env._("At %s", ctx.fmt_date(ctx.date_to)), 'type': 'hbar', 'unit': 'monetary',
                'labels': [r['group'] for r in top], 'datasets': [{'label': env._("Value"), 'data': [r['value'] for r in top], 'slot': 1}],
            }] if top else [],
            'columns': columns,
            'rows': page,
            'totals': {'qty': sum(r['qty'] for r in rows), 'value': total, 'previous': prev_total,
                       'change': total - prev_total, 'products': sum(r['products'] for r in rows)},
            'count': len(rows),
            'order': effective,
            'notes': [env._("Valuation at the end of the period and of the comparison period, as Odoo computes it "
                            "(product Total Value with the costing method of each category). Internal and transit "
                            "locations of the selected companies."), qty_note(env)] + negative_note(env, self.negative),
        }


# ----------------------------------------------------------------------
# Movements
# ----------------------------------------------------------------------
MOVE_KINDS = {
    'all': [],
    'in': [('is_in', '=', True), ('is_inventory', '=', False)],
    'out': [('is_out', '=', True), ('is_inventory', '=', False), ('is_scrap', '=', False)],
    'internal': [('location_id.usage', '=', 'internal'), ('location_dest_id.usage', '=', 'internal')],
    'adjustment': [('is_inventory', '=', True)],
    'scrap': [('is_scrap', '=', True)],
}


def move_kind_label(env, move):
    if move.get('is_inventory'):
        return env._("Adjustment")
    if move.get('is_scrap'):
        return env._("Scrap")
    if move.get('is_in'):
        return env._("In")
    if move.get('is_out'):
        return env._("Out")
    return env._("Internal")


class MoveMixin(StockMixin):
    model = 'stock.move'
    snapshot = False
    filters = ('period', 'company', 'branch', 'warehouse', 'product', 'category')
    kind = 'all'

    def domain(self, previous=False):
        return (self.done_moves_domain() + self.ctx.date_domain('date', previous=previous)
                + MOVE_KINDS[self.kind])


class MoveDetail(MoveMixin, DetailReport):
    default_order = 'date desc, id desc'
    currency_field = 'company_currency_id'
    extra_fields = ('is_in', 'is_out', 'is_inventory', 'is_scrap', 'picking_id')
    base_spec = (
        ('date', _lt("Date"), 'datetime', False),
        ('reference', _lt("Reference"), 'char', False),
        ('product_id', _lt("Product"), 'char', False),
        ('location_id', _lt("From"), 'char', False),
        ('location_dest_id', _lt("To"), 'char', False),
        ('product_qty', _lt("Quantity"), 'float', True),
    )

    def get_fields_spec(self):
        spec = self.base_spec
        if self.show_value:
            spec = spec + (('value', _lt("Value"), 'monetary', True),)
        return spec

    def total_aggregate(self, key):
        return 'sum_currency' if key == 'value' else 'sum'

    def record_action(self, rec):
        if rec.get('picking_id'):
            return {'type': 'ir.actions.act_window', 'res_model': 'stock.picking', 'res_id': rec['picking_id'][0],
                    'views': [[False, 'form']], 'target': 'current'}
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.move', 'res_id': rec['id'],
                'views': [[False, 'form']], 'target': 'current'}

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] = self.value_notes() + result['notes'] + [qty_note(self.env)]
        return result


@register
class MovementHistory(MoveDetail):
    key = 'inventory_stock_movement_history'
    title = _lt("Stock Movement History")
    filters = ('period', 'company', 'branch', 'warehouse', 'move_kind', 'product', 'category')
    notes = (_lt("Done stock moves in the period. Value = the move's valuation (negative when goods leave stock)."),)

    @classmethod
    def selection_options(cls, env, name):
        if name == 'move_kind':
            return [['all', env._("All movements")], ['in', env._("Stock in")], ['out', env._("Stock out")],
                    ['internal', env._("Internal transfers")], ['adjustment', env._("Inventory adjustments")],
                    ['scrap', env._("Scrap")]]
        return super().selection_options(env, name)

    @property
    def kind(self):
        value = self.ctx.raw.get('move_kind')
        return value if value in MOVE_KINDS else 'all'

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        moves = {m['id']: m for m in self.env['stock.move'].browse([r['id'] for r in result['rows']]).read(
            ['is_in', 'is_out', 'is_inventory', 'is_scrap'])}
        for row in result['rows']:
            row['kind'] = move_kind_label(self.env, moves.get(row['id'], {}))
        result['columns'].insert(2, column('kind', self.env._("Type"), 'char'))
        return result

    def kpis(self):
        domain = self.domain()
        Move = self.env['stock.move']
        [(count, docs)] = Move._read_group(domain, [], ['__count', 'reference:count_distinct'])
        [(qty_in,)] = Move._read_group(domain + [('is_in', '=', True)], [], ['product_qty:sum'])
        [(qty_out,)] = Move._read_group(domain + [('is_out', '=', True)], [], ['product_qty:sum'])
        return [
            {'key': 'moves', 'label': self.env._("Movements"), 'unit': 'number', 'value': count, 'comparable': False},
            {'key': 'documents', 'label': self.env._("Documents"), 'unit': 'number', 'value': docs, 'comparable': False},
            {'key': 'in', 'label': self.env._("Units In"), 'unit': 'float', 'value': qty_in or 0.0, 'comparable': False},
            {'key': 'out', 'label': self.env._("Units Out"), 'unit': 'float', 'value': qty_out or 0.0, 'comparable': False},
        ]


MOVE_DIMENSIONS = {
    'product': ('product_id', _lt("Product")),
    'category': ('product_id.categ_id', _lt("Product Category")),
    'partner': ('picking_id.partner_id', _lt("Partner")),
    'operation': ('picking_type_id', _lt("Operation Type")),
}


class MoveGrouped(MoveMixin, GroupedReport):
    filters = ('period', 'company', 'branch', 'warehouse', 'dimension', 'product', 'category')
    filter_labels = {'dimension': _lt("Group by")}
    compare = share = True
    sort_key = 'qty'
    value_sign = 1
    empty_label = _lt("None")

    @classmethod
    def selection_options(cls, env, name):
        if name == 'dimension':
            return [[k, tr(env, v[1])] for k, v in MOVE_DIMENSIONS.items()]
        return super().selection_options(env, name)

    @property
    def dimension(self):
        value = self.ctx.raw.get('dimension')
        return value if value in MOVE_DIMENSIONS else 'product'

    def get_groupby(self):
        return MOVE_DIMENSIONS[self.dimension][0]

    def get_group_label(self):
        return tr(self.env, MOVE_DIMENSIONS[self.dimension][1])

    def get_measures(self):
        measures = [
            M('documents', _lt("Transfers"), 'picking_id:count_distinct', 'integer', total=False),
            M('moves', _lt("Moves"), '__count', 'integer', kpi=True),
            M('qty', _lt("Quantity"), 'product_qty:sum', 'float', kpi=True),
        ]
        if self.show_value:
            measures.append(M('value', _lt("Value"), 'value:sum_currency', kpi=True, sign=self.value_sign))
        return measures

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] = self.value_notes() + result['notes'] + [qty_note(self.env)]
        return result


@register
class StockIn(MoveGrouped):
    key = 'inventory_stock_in_report'
    title = _lt("Stock In Report")
    kind = 'in'
    notes = (_lt("Done moves into stock: receipts, customer returns and manufactured products. "
                 "Inventory adjustments are in their own report."),)


@register
class StockOut(MoveGrouped):
    key = 'inventory_stock_out_report'
    title = _lt("Stock Out Report")
    kind = 'out'
    value_sign = -1
    notes = (_lt("Done moves out of stock: deliveries, POS sales, vendor returns and components consumed. "
                 "Value = cost of the goods that left stock. Scrap and adjustments are excluded."),)


@register
class InternalTransfers(MoveDetail):
    key = 'inventory_internal_transfer_report'
    title = _lt("Internal Transfer Report")
    kind = 'internal'
    base_spec = MoveDetail.base_spec + (('picking_type_id', _lt("Operation Type"), 'char', False),)
    notes = (_lt("Done moves from one internal location to another (no change in total stock or value)."),)

    def get_fields_spec(self):
        return self.base_spec

    def kpis(self):
        [(count, docs, qty)] = self.env['stock.move']._read_group(
            self.domain(), [], ['__count', 'reference:count_distinct', 'product_qty:sum'])
        [(prev_count,)] = self.env['stock.move']._read_group(self.domain(previous=True), [], ['__count'])
        return [
            {'key': 'documents', 'label': self.env._("Transfers"), 'unit': 'number', 'value': docs, 'comparable': False},
            {'key': 'moves', 'label': self.env._("Moves"), 'unit': 'number', 'value': count, 'previous': prev_count,
             'growth': growth(count, prev_count), 'comparable': True},
            {'key': 'qty', 'label': self.env._("Units Moved"), 'unit': 'float', 'value': qty or 0.0, 'comparable': False},
        ]

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        result['notes'] = [n for n in result['notes'] if n != tr(self.env, VALUE_HIDDEN)]
        return result


@register
class InventoryAdjustments(MoveDetail):
    key = 'inventory_inventory_adjustment_report'
    title = _lt("Inventory Adjustment Report")
    kind = 'adjustment'
    notes = (_lt("Applied inventory counts in the period. Positive quantity = stock found (gain), "
                 "negative = stock missing (loss)."),)

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        moves = {m['id']: m for m in self.env['stock.move'].browse([r['id'] for r in result['rows']]).read(['is_out'])}
        for row in result['rows']:
            if moves.get(row['id'], {}).get('is_out'):
                row['product_qty'] = -row['product_qty']
        # signed quantity total: gains - losses
        Move = self.env['stock.move']
        [(gain,)] = Move._read_group(self.domain() + [('is_in', '=', True)], [], ['product_qty:sum'])
        [(loss,)] = Move._read_group(self.domain() + [('is_out', '=', True)], [], ['product_qty:sum'])
        result['totals']['product_qty'] = (gain or 0.0) - (loss or 0.0)
        return result

    def kpis(self):
        Move = self.env['stock.move']
        domain = self.domain()
        [(count,)] = Move._read_group(domain, [], ['__count'])
        kpis = [{'key': 'lines', 'label': self.env._("Adjusted Lines"), 'unit': 'number', 'value': count, 'comparable': False}]
        if self.show_value:
            [(gain,)] = Move._read_group(domain + [('is_in', '=', True)], [], ['value:sum_currency'])
            [(loss,)] = Move._read_group(domain + [('is_out', '=', True)], [], ['value:sum_currency'])
            kpis += [
                {'key': 'gain', 'label': self.env._("Value Gained"), 'unit': 'monetary', 'value': gain or 0.0, 'comparable': False},
                {'key': 'loss', 'label': self.env._("Value Lost"), 'unit': 'monetary', 'value': -(loss or 0.0) or 0.0,
                 'comparable': False, 'higher_is_better': False},
                {'key': 'net', 'label': self.env._("Net Adjustment"), 'unit': 'monetary',
                 'value': (gain or 0.0) + (loss or 0.0), 'comparable': False},
            ]
        return kpis


# ----------------------------------------------------------------------
# Replenishment and availability
# ----------------------------------------------------------------------
@register
class LowStock(StockMixin, BaseReport):
    key = 'inventory_low_stock_report'
    title = _lt("Low Stock Report")
    filters = ('company', 'branch', 'warehouse', 'availability', 'product', 'category')
    filter_labels = {'availability': _lt("Show")}

    @classmethod
    def selection_options(cls, env, name):
        if name == 'availability':
            return [['rules', env._("Below reordering rule minimum")], ['negative', env._("Forecast below zero")]]
        return []

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        rows = []
        if ctx.raw.get('availability') == 'negative':
            products = self.product_env().search(self.product_domain())
            for product in products:
                if product.uom_id.compare(product.virtual_available, 0) < 0:
                    rows.append(self.row(product, product.qty_available, product.virtual_available, None, None,
                                         -product.virtual_available, None))
            note = env._("Storable products whose forecast (on hand + incoming - outgoing) is below zero, "
                         "with or without a reordering rule.")
        else:
            Orderpoint = ctx.company_env['stock.warehouse.orderpoint']
            domain = ([('trigger', 'in', ('auto', 'manual'))] + ctx.company_domain()
                      + ctx.in_domain('warehouse_ids', 'warehouse_id') + ctx.in_domain('product_ids', 'product_id')
                      + ctx.categ_domain('product_id.categ_id'))
            for point in Orderpoint.search(domain):
                if point.product_uom.compare(point.qty_forecast, point.product_min_qty) < 0 \
                        if 'product_uom' in point._fields else point.qty_forecast < point.product_min_qty:
                    rows.append(self.row(point.product_id, point.qty_on_hand, point.qty_forecast,
                                         point.product_min_qty, point.product_max_qty, point.qty_to_order,
                                         point.warehouse_id.display_name))
            note = env._("Reordering rules whose forecast is below the minimum (Inventory > Operations > "
                         "Replenishment shows the same rules).")
        page, effective = self.paged(rows, offset, limit, order, 'shortfall desc',
                                     ('group', 'on_hand', 'forecast', 'min', 'to_order', 'shortfall'))
        out_of_stock = sum(1 for r in rows if r['on_hand'] <= 0)
        return {
            'kpis': [
                {'key': 'count', 'label': env._("Products Low on Stock"), 'unit': 'number', 'value': len(rows),
                 'comparable': False, 'higher_is_better': False},
                {'key': 'out', 'label': env._("Out of Stock"), 'unit': 'number', 'value': out_of_stock,
                 'comparable': False, 'higher_is_better': False},
                {'key': 'to_order', 'label': env._("Units to Order"), 'unit': 'float',
                 'value': sum(r['to_order'] or 0.0 for r in rows), 'comparable': False},
            ],
            'columns': [
                column('group', env._("Product"), 'char', sortable='group'),
                column('warehouse', env._("Warehouse"), 'char'),
                column('vendor', env._("Main Vendor"), 'char'),
                column('on_hand', env._("On Hand"), 'float', sortable='on_hand'),
                column('forecast', env._("Forecast"), 'float', sortable='forecast'),
                column('min', env._("Minimum"), 'float', sortable='min'),
                column('max', env._("Maximum"), 'float'),
                column('shortfall', env._("Below Minimum by"), 'float', sortable='shortfall'),
                column('to_order', env._("Suggested Order"), 'float', total=True, sortable='to_order'),
                column('status', env._("Status"), 'char'),
            ],
            'rows': page,
            'totals': {'to_order': sum(r['to_order'] or 0.0 for r in rows)},
            'count': len(rows),
            'order': effective,
            'notes': [note, qty_note(env)],
        }

    def row(self, product, on_hand, forecast, minimum, maximum, to_order, warehouse):
        env = self.env
        seller = product.seller_ids[:1] if 'seller_ids' in product._fields else False
        return {
            'id': f"{product.id}-{warehouse or ''}", 'group': product.display_name, 'warehouse': warehouse or '',
            'vendor': seller.partner_id.display_name if seller else '',
            'on_hand': on_hand, 'forecast': forecast, 'min': minimum, 'max': maximum,
            'shortfall': (minimum or 0.0) - forecast, 'to_order': to_order,
            'status': env._("Out of stock") if on_hand <= 0 else env._("Low"),
            '_drill': self.product_drill(product.id, product.display_name),
        }


AVAILABILITY = {
    'all': None,
    'available': lambda p: p['free'] > 0,
    'out': lambda p: p['on_hand'] <= 0,
    'negative': lambda p: p['forecast'] < 0,
    'incoming': lambda p: p['incoming'] > 0,
}


@register
class ProductAvailability(StockMixin, BaseReport):
    key = 'inventory_product_availability_report'
    title = _lt("Product Availability Report")
    filters = ('company', 'branch', 'warehouse', 'availability', 'product', 'category')
    filter_labels = {'availability': _lt("Show")}

    @classmethod
    def selection_options(cls, env, name):
        if name == 'availability':
            return [['all', env._("All storable products")], ['available', env._("Available to sell")],
                    ['out', env._("Out of stock")], ['negative', env._("Forecast below zero")],
                    ['incoming', env._("With incoming goods")]]
        return []

    def compute(self, offset, limit, order):
        env = self.env
        products = self.product_env().search(self.product_domain())
        # archived products still holding stock (the stock is real, the product list hides them)
        stocked = self.env['stock.quant'].with_context(active_test=False)._read_group(
            self.quant_domain() + [('product_id.active', '=', False)], ['product_id'], ['quantity:sum'])
        archived = {p.id for p, qty in stocked if qty}
        products |= self.product_env(active_test=False).browse(archived)
        rows = []
        for product in products:
            name = product.display_name if product.active else env._("%s (archived)", product.display_name)
            row = {
                'id': product.id, 'group': name, 'on_hand': product.qty_available,
                'free': product.free_qty, 'incoming': product.incoming_qty, 'outgoing': product.outgoing_qty,
                'forecast': product.virtual_available, 'uom': product.uom_id.name,
                '_drill': self.product_drill(product.id, product.display_name),
            }
            row['reserved'] = row['on_hand'] - row['free']
            rows.append(row)
        test = AVAILABILITY.get(self.ctx.raw.get('availability') or 'all')
        if test:
            rows = [r for r in rows if test(r)]
        page, effective = self.paged(rows, offset, limit, order, 'group asc',
                                     ('group', 'on_hand', 'reserved', 'free', 'incoming', 'outgoing', 'forecast'))
        totals = {k: sum(r[k] for r in rows) for k in ('on_hand', 'reserved', 'free', 'incoming', 'outgoing', 'forecast')}
        return {
            'kpis': [
                {'key': 'products', 'label': env._("Products"), 'unit': 'number', 'value': len(rows), 'comparable': False},
                {'key': 'available', 'label': env._("Available to Sell"), 'unit': 'number',
                 'value': sum(1 for r in rows if r['free'] > 0), 'comparable': False},
                {'key': 'out', 'label': env._("Out of Stock"), 'unit': 'number',
                 'value': sum(1 for r in rows if r['on_hand'] <= 0), 'comparable': False, 'higher_is_better': False},
            ],
            'columns': [
                column('group', env._("Product"), 'char', sortable='group'),
                column('uom', env._("Unit"), 'char'),
                column('on_hand', env._("On Hand"), 'float', total=True, sortable='on_hand'),
                column('reserved', env._("Reserved"), 'float', total=True, sortable='reserved'),
                column('free', env._("Free to Use"), 'float', total=True, sortable='free'),
                column('incoming', env._("Incoming"), 'float', total=True, sortable='incoming'),
                column('outgoing', env._("Outgoing"), 'float', total=True, sortable='outgoing'),
                column('forecast', env._("Forecast"), 'float', total=True, sortable='forecast'),
            ],
            'rows': page,
            'totals': totals,
            'count': len(rows),
            'order': effective,
            'notes': [env._("Same figures as the product form: On Hand, Free to Use (on hand minus reserved), "
                            "Incoming and Outgoing (planned transfers) and Forecast."), qty_note(env)],
        }


# ----------------------------------------------------------------------
# Slow-moving, dead stock, aging
# ----------------------------------------------------------------------
class MovementAnalysis(StockMixin, BaseReport):
    filters = ('company', 'branch', 'warehouse', 'window', 'product', 'category')
    filter_labels = {'window': _lt("Look-back")}

    def out_domain(self):
        return self.done_moves_domain() + MOVE_KINDS['out']

    def stocked(self):
        """ {product: on hand} for products with stock now. """
        return {p: q for p, q in self.env['stock.quant']._read_group(self.quant_domain(), ['product_id'], ['quantity:sum'])
                if p.uom_id.compare(q, 0) > 0}

    def analyse(self):
        ctx = self.ctx
        days = self.window_days()
        since = ctx.utc_start(ctx.today - timedelta(days=days - 1))
        stocked = self.stocked()
        ids = [p.id for p in stocked]
        Move = self.env['stock.move']
        last_out = dict(Move._read_group(self.out_domain() + [('product_id', 'in', ids)], ['product_id'], ['date:max']))
        recent = dict(Move._read_group(self.out_domain() + [('product_id', 'in', ids), ('date', '>=', since)],
                                       ['product_id'], ['product_qty:sum']))
        first_in = dict(self.env['stock.quant']._read_group(self.quant_domain() + [('product_id', 'in', ids)],
                                                            ['product_id'], ['in_date:min']))
        values = {k[0]: v for k, v in self.quant_values(self.quant_domain(), ['product_id']).items()}
        rows = []
        for product, qty in stocked.items():
            last = last_out.get(product)
            out_qty = recent.get(product) or 0.0
            daily = out_qty / days
            rows.append({
                'id': product.id, 'group': product.display_name, 'category': product.categ_id.display_name,
                'on_hand': qty, 'value': values.get(product, 0.0) if self.show_value else None,
                'out_qty': out_qty, 'last_out': fields.Datetime.to_string(last) if last else None,
                'days_since': (ctx.today - ctx.local_date(last)).days if last else None,
                'in_stock_since': fields.Datetime.to_string(first_in[product]) if first_in.get(product) else None,
                'cover': qty / daily if daily else None,
                '_drill': self.product_drill(product.id, product.display_name),
            })
        return rows, days

    def payload(self, rows, offset, limit, order, default, extra_columns, kpis, notes):
        env = self.env
        page, effective = self.paged(rows, offset, limit, order, default,
                                     ('group', 'on_hand', 'value', 'out_qty', 'last_out', 'days_since', 'cover', 'in_stock_since'))
        columns = [column('group', env._("Product"), 'char', sortable='group'),
                   column('category', env._("Category"), 'char'),
                   column('on_hand', env._("On Hand"), 'float', total=True, sortable='on_hand')]
        if self.show_value:
            columns.append(column('value', env._("Stock Value"), 'monetary', total=True, sortable='value'))
        columns += extra_columns
        totals = {'on_hand': sum(r['on_hand'] for r in rows), 'out_qty': sum(r['out_qty'] for r in rows)}
        if self.show_value:
            totals['value'] = sum(r['value'] or 0.0 for r in rows)
        return {
            'kpis': kpis + ([{'key': 'value', 'label': env._("Value Tied Up"), 'unit': 'monetary',
                              'value': totals.get('value', 0.0), 'comparable': False, 'higher_is_better': False}]
                            if self.show_value else []),
            'columns': columns, 'rows': page, 'totals': totals, 'count': len(rows), 'order': effective,
            'notes': notes + self.value_notes() + [qty_note(env)],
        }


@register
class SlowMoving(MovementAnalysis):
    key = 'inventory_slow_moving_products'
    title = _lt("Slow-moving Products")

    def snapshot_label(self):
        return self.env._("Stock as of today; sales and consumption of the last %s days", self.window_days())

    def compute(self, offset, limit, order):
        env = self.env
        rows, days = self.analyse()
        rows = [r for r in rows if r['out_qty'] > 0 and r['cover'] and r['cover'] > days]
        return self.payload(rows, offset, limit, order, 'cover desc', [
            column('out_qty', env._("Out in Last %s Days", days), 'float', total=True, sortable='out_qty'),
            column('cover', env._("Days of Stock at This Rate"), 'float', sortable='cover'),
            column('last_out', env._("Last Out"), 'datetime', sortable='last_out'),
        ], [{'key': 'count', 'label': env._("Slow-moving Products"), 'unit': 'number', 'value': len(rows),
             'comparable': False, 'higher_is_better': False}],
            [env._("Products in stock that moved out in the last %(days)s days, but so slowly that the current "
                   "stock would last more than %(days)s days at that rate. Products with no movement at all are in "
                   "the Dead Stock report.", days=days)])


@register
class DeadStock(MovementAnalysis):
    key = 'inventory_dead_stock_report'
    title = _lt("Dead Stock Report")

    def snapshot_label(self):
        return self.env._("Stock as of today with no movement out in the last %s days", self.window_days())

    def compute(self, offset, limit, order):
        env = self.env
        rows, days = self.analyse()
        rows = [r for r in rows if not r['out_qty']]
        default = 'value desc' if self.show_value else 'on_hand desc'
        return self.payload(rows, offset, limit, order, default, [
            column('last_out', env._("Last Out"), 'datetime', sortable='last_out'),
            column('days_since', env._("Days Since Last Out"), 'integer', sortable='days_since'),
            column('in_stock_since', env._("Oldest Stock Received"), 'datetime', sortable='in_stock_since'),
        ], [{'key': 'count', 'label': env._("Dead Stock Products"), 'unit': 'number', 'value': len(rows),
             'comparable': False, 'higher_is_better': False}],
            [env._("Products in stock with no delivery, sale or consumption in the last %s days. "
                   "\"Last Out\" is empty when the product never left stock.", days)])


@register
class InventoryAging(StockMixin, BaseReport):
    key = 'inventory_inventory_aging'
    title = _lt("Inventory Aging")

    def bucket_label(self, low, high):
        return self.env._("Over %s days", low - 1) if high is None else self.env._("%(low)s–%(high)s days", low=low, high=high)

    def bucket_domain(self, low, high):
        ctx = self.ctx
        domain = [('in_date', '<', ctx.utc_start(ctx.today - timedelta(days=low - 1)))] if low else []
        if high is not None:
            domain.append(('in_date', '>=', ctx.utc_start(ctx.today - timedelta(days=high))))
        return domain

    def compute(self, offset, limit, order):
        env = self.env
        Quant = env['stock.quant']
        domain = self.quant_domain() + [('quantity', '>', 0)]
        key, direction = 'qty', 'desc'
        if order in ('group asc', 'group desc', 'qty asc', 'qty desc'):
            key, direction = order.split()
        rg_order = f"{'product_id' if key == 'group' else 'quantity:sum'} {direction}"
        count = len(Quant._read_group(domain, ['product_id'], ['__count']))
        page = Quant._read_group(domain, ['product_id'], ['quantity:sum', 'in_date:min'],
                                 offset=offset, limit=limit, order=rg_order)
        ids = [p.id for p, _q, _d in page]
        buckets = []
        for index, (low, high) in enumerate(AGE_BUCKETS):
            bdomain = domain + self.bucket_domain(low, high)
            per_product = dict(Quant._read_group(bdomain + [('product_id', 'in', ids)], ['product_id'], ['quantity:sum']))
            [(total,)] = Quant._read_group(bdomain, [], ['quantity:sum'])
            value = self.quant_values(bdomain, []).get((), 0.0) if self.show_value else None
            buckets.append((f"b{index}", self.bucket_label(low, high), per_product, total or 0.0, value))
        values = {k[0]: v for k, v in self.quant_values(domain + [('product_id', 'in', ids)], ['product_id']).items()}
        rows = []
        for product, qty, oldest in page:
            row = {'id': product.id, 'group': product.display_name, 'qty': qty,
                   'oldest': fields.Datetime.to_string(oldest) if oldest else None,
                   '_drill': self.product_drill(product.id, product.display_name)}
            for bkey, _label, per_product, _total, _value in buckets:
                row[bkey] = per_product.get(product, 0.0)
            if self.show_value:
                row['value'] = values.get(product, 0.0)
            rows.append(row)
        [(total_qty,)] = Quant._read_group(domain, [], ['quantity:sum'])
        totals = {'qty': total_qty or 0.0, **{b[0]: b[3] for b in buckets}}
        columns = [column('group', env._("Product"), 'char', sortable='group'),
                   column('qty', env._("On Hand"), 'float', total=True, sortable='qty')]
        columns += [column(bkey, label, 'float', total=True) for bkey, label, *_rest in buckets]
        columns.append(column('oldest', env._("Oldest Receipt"), 'datetime'))
        if self.show_value:
            columns.append(column('value', env._("Value"), 'monetary', total=True))
            totals['value'] = sum(b[4] for b in buckets)
        use_value = self.show_value
        chart_data = [b[4] if use_value else b[3] for b in buckets]
        old_qty = sum(b[3] for b in buckets[3:])
        return {
            'kpis': [
                {'key': 'qty', 'label': env._("Units on Hand"), 'unit': 'float', 'value': total_qty or 0.0, 'comparable': False},
                {'key': 'old', 'label': env._("Units Older than 90 Days"), 'unit': 'float', 'value': old_qty,
                 'comparable': False, 'higher_is_better': False},
                {'key': 'old_share', 'label': env._("Share Older than 90 Days"), 'unit': 'percent',
                 'value': ratio(old_qty, total_qty, 100.0), 'comparable': False, 'higher_is_better': False},
            ],
            'charts': [{
                'key': 'aging', 'title': env._("Stock value by age") if use_value else env._("Units by age"),
                'subtitle': env._("Days since the stock was received"), 'type': 'bar',
                'unit': 'monetary' if use_value else 'float', 'labels': [b[1] for b in buckets],
                'datasets': [{'label': env._("Value") if use_value else env._("Units"), 'data': chart_data, 'slot': 1}],
            }],
            'columns': columns, 'rows': rows, 'totals': totals, 'count': count, 'order': f"{key} {direction}",
            'notes': [env._("Age = days since each quantity was received in stock (Odoo's incoming date of the quant). "
                            "Negative quantities (stock delivered before it was received) are left out, so the total "
                            "can exceed the Current Stock report."),
                      *self.value_notes(), qty_note(env)],
        }


@register
class InventoryTurnover(StockMixin, ProductValuation, BaseReport):
    key = 'inventory_inventory_turnover'
    title = _lt("Inventory Turnover")
    filters = ('period', 'company', 'branch', 'warehouse', 'product', 'category')
    snapshot = False

    def compute(self, offset, limit, order):
        env, ctx = self.env, self.ctx
        days = (ctx.date_to - ctx.date_from).days + 1
        Move = env['stock.move']
        out_domain = (self.done_moves_domain() + MOVE_KINDS['out']
                      + ctx.date_domain('date') + [('product_id.is_storable', '=', True)])
        out_qty = dict(Move._read_group(out_domain, ['product_id'], ['product_qty:sum']))
        cogs = {}
        if self.show_value:
            cogs = {k[0]: -v for k, v in sum_by_company(ctx, 'stock.move', out_domain, ['product_id'], 'value:sum').items()}
        ids = sorted(set(self.moved_products(ctx.date_to)))
        closing = self.valuation_at(ctx.date_to, ids)
        opening = self.valuation_at(ctx.date_from - timedelta(days=1), ids)
        products = env['product.product'].with_context(active_test=False).browse(ids)
        negative = [p for p in products if opening.get(p.id, (0, 0))[0] < 0 or closing.get(p.id, (0, 0))[0] < 0]
        rows = []
        for product in products:
            open_qty, open_value = opening.get(product.id, (0.0, 0.0))
            close_qty, close_value = closing.get(product.id, (0.0, 0.0))
            qty_out = out_qty.get(product, 0.0)
            if not (qty_out or open_qty or close_qty):
                continue
            avg_qty = (open_qty + close_qty) / 2
            row = {'id': product.id, 'group': product.display_name, 'out_qty': qty_out, 'avg_qty': avg_qty,
                   'turnover': ratio(qty_out, avg_qty) if avg_qty > 0 else None,
                   '_drill': self.product_drill(product.id, product.display_name)}
            if self.show_value:
                avg_value = (open_value + close_value) / 2
                row.update(cogs=cogs.get(product, 0.0), open_value=open_value, close_value=close_value,
                           avg_value=avg_value,
                           turnover=ratio(cogs.get(product, 0.0), avg_value) if avg_value > 0 else None)
            row['days'] = days / row['turnover'] if row['turnover'] else None
            rows.append(row)
        page, effective = self.paged(rows, offset, limit, order, 'turnover desc',
                                     ('group', 'out_qty', 'avg_qty', 'cogs', 'avg_value', 'turnover', 'days'))
        columns = [column('group', env._("Product"), 'char', sortable='group'),
                   column('out_qty', env._("Units Out"), 'float', total=True, sortable='out_qty'),
                   column('avg_qty', env._("Average Units in Stock"), 'float', sortable='avg_qty')]
        totals = {'out_qty': sum(r['out_qty'] for r in rows)}
        total_turnover = None
        if self.show_value:
            columns += [column('cogs', env._("Cost of Goods Out"), 'monetary', total=True, sortable='cogs'),
                        column('open_value', env._("Opening Value"), 'monetary', total=True),
                        column('close_value', env._("Closing Value"), 'monetary', total=True),
                        column('avg_value', env._("Average Stock Value"), 'monetary', total=True, sortable='avg_value')]
            for key in ('cogs', 'open_value', 'close_value', 'avg_value'):
                totals[key] = sum(r[key] for r in rows)
            total_turnover = ratio(totals['cogs'], totals['avg_value']) if totals['avg_value'] > 0 else None
        else:
            avg_qty = sum(r['avg_qty'] for r in rows)
            total_turnover = ratio(totals['out_qty'], avg_qty) if avg_qty > 0 else None
        columns += [column('turnover', env._("Turnover"), 'float', sortable='turnover'),
                    column('days', env._("Days of Inventory"), 'float', sortable='days')]
        return {
            'kpis': [
                {'key': 'turnover', 'label': env._("Turnover (period)"), 'unit': 'float', 'value': total_turnover,
                 'comparable': False},
                {'key': 'days', 'label': env._("Days of Inventory"), 'unit': 'float',
                 'value': days / total_turnover if total_turnover else None, 'comparable': False, 'higher_is_better': False},
            ] + ([{'key': 'cogs', 'label': env._("Cost of Goods Out"), 'unit': 'monetary', 'value': totals['cogs'],
                   'comparable': False}] if self.show_value else []),
            'columns': columns, 'rows': page, 'totals': totals, 'count': len(rows), 'order': effective,
            'notes': [env._("Turnover = cost of goods out in the period / average stock value ((opening + closing) / 2); "
                            "days of inventory = days in the period / turnover. Without access to values the "
                            "turnover is computed on quantities.")] + self.value_notes() + [qty_note(env)]
                     + negative_note(env, negative),
        }


# ----------------------------------------------------------------------
# Expiry (needs the Product Expiry app)
# ----------------------------------------------------------------------
@register
class ExpiryReport(StockMixin, DetailReport):
    key = 'inventory_expiry_report'
    title = _lt("Expiry Report")
    model = 'stock.quant'
    filters = ('company', 'branch', 'warehouse', 'window', 'product', 'category')
    filter_labels = {'window': _lt("Show")}
    default_order = 'expiration_date asc, id'
    fields_spec = (
        ('product_id', _lt("Product"), 'char', False),
        ('lot_id', _lt("Lot / Serial"), 'char', False),
        ('location_id', _lt("Location"), 'char', False),
        ('expiration_date', _lt("Expiration Date"), 'datetime', False),
        ('quantity', _lt("On Hand"), 'float', True),
    )

    @classmethod
    def missing_models(cls, env):
        missing = super().missing_models(env)
        if not missing and 'expiration_date' not in env['stock.quant']._fields:
            missing.append('product_expiry')
        return missing

    @classmethod
    def selection_options(cls, env, name):
        if name == 'window':
            return [['90', env._("Expired or expiring within 90 days")], ['30', env._("Expired or expiring within 30 days")],
                    ['expired', env._("Expired only")], ['all', env._("All lots with an expiration date")]]
        return []

    def domain(self, previous=False):
        ctx = self.ctx
        domain = self.quant_domain() + [('quantity', '>', 0), ('expiration_date', '!=', False)]
        window = ctx.raw.get('window') or '90'
        if window == 'expired':
            domain.append(('expiration_date', '<', fields.Datetime.now()))
        elif window in ('30', '90'):
            domain.append(('expiration_date', '<', ctx.utc_start(ctx.today + timedelta(days=int(window) + 1))))
        return domain

    def record_action(self, rec):
        return {'type': 'ir.actions.act_window', 'res_model': 'stock.lot', 'res_id': rec['lot_id'][0],
                'views': [[False, 'form']], 'target': 'current'} if rec.get('lot_id') else None

    def kpis(self):
        Quant = self.env['stock.quant']
        base = self.quant_domain() + [('quantity', '>', 0), ('expiration_date', '!=', False)]
        now = fields.Datetime.now()
        [(expired_lots, expired_qty)] = Quant._read_group(base + [('expiration_date', '<', now)], [], ['lot_id:count_distinct', 'quantity:sum'])
        soon = base + [('expiration_date', '>=', now), ('expiration_date', '<', now + timedelta(days=30))]
        [(soon_lots,)] = Quant._read_group(soon, [], ['lot_id:count_distinct'])
        kpis = [
            {'key': 'expired', 'label': self.env._("Expired Lots in Stock"), 'unit': 'number', 'value': expired_lots,
             'comparable': False, 'higher_is_better': False},
            {'key': 'expired_qty', 'label': self.env._("Expired Units"), 'unit': 'float', 'value': expired_qty or 0.0,
             'comparable': False, 'higher_is_better': False},
            {'key': 'soon', 'label': self.env._("Lots Expiring within 30 Days"), 'unit': 'number', 'value': soon_lots,
             'comparable': False, 'higher_is_better': False},
        ]
        if self.show_value:
            kpis.append({'key': 'expired_value', 'label': self.env._("Expired Stock Value"), 'unit': 'monetary',
                         'value': self.quant_values(base + [('expiration_date', '<', now)], []).get((), 0.0),
                         'comparable': False, 'higher_is_better': False})
        return kpis

    def compute(self, offset, limit, order):
        result = super().compute(offset, limit, order)
        env, ctx = self.env, self.ctx
        quants = env['stock.quant'].browse([r['id'] for r in result['rows']])
        values = {}
        if self.show_value:
            for company, company_quants in quants.grouped('company_id').items():
                for quant in company_quants.with_company(company):
                    values[quant.id] = ctx.to_currency(quant.value, company)
        expiry = {q.id: q.expiration_date for q in quants}
        for row in result['rows']:
            exp = expiry.get(row['id'])
            days = (ctx.local_date(exp) - ctx.today).days if exp else None
            row['days_left'] = days
            row['status'] = (env._("Expired") if days is not None and days < 0 else
                             env._("Expires within 30 days") if days is not None and days <= 30 else env._("OK"))
            if self.show_value:
                row['value'] = values.get(row['id'], 0.0)
        result['columns'] += [column('days_left', env._("Days Left"), 'integer'), column('status', env._("Status"), 'char')]
        if self.show_value:
            result['columns'].append(column('value', env._("Value"), 'monetary', total=True))
            result['totals']['value'] = self.quant_values(self.domain(), []).get((), 0.0)
        result['notes'] = [env._("Lots in stock with an expiration date (Product Expiry app).")] + self.value_notes()
        return result

    def snapshot_label(self):
        return self.env._("Stock as of today")
