from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

from ..services.context import ReportContext
from ..services.registry import REPORTS
from .common import available_keys, requires


@tagged('post_install', '-at_install')
class TestInventoryPurchaseReports(TransactionCase):
    """ Phase C reports reconcile with Odoo's own figures. """

    def setUp(self):
        super().setUp()
        self.admin = self.env.ref('base.user_admin')
        self.engine = self.env['afkary.report.engine'].with_user(self.admin)
        self.filters = {'period': 'this_year'}
        self.ctx = ReportContext(self.engine.env, self.filters)

    def run_all(self, key, filters=None):
        return self.engine.run_report(key, filters or self.filters, 0, 500)

    def kpi(self, result, key):
        return next(k for k in result['kpis'] if k['key'] == key)['value']

    def internal_quant_domain(self):
        return [('location_id.usage', '=', 'internal'), ('company_id', 'in', self.ctx.companies.ids)]

    def stock_value(self):
        """ Sum of quant values, each in its own company environment (Inventory > Stock, Total Value). """
        total = 0.0
        for company in self.ctx.companies:
            quants = self.env['stock.quant'].with_user(self.admin).with_company(company).search(
                self.internal_quant_domain() + [('company_id', '=', company.id)])
            total += self.ctx.to_currency(sum(quants.mapped('value')), company)
        return total

    def test_all_inventory_and_purchase_reports_run_with_every_option(self):
        Definition = self.env['afkary.report.definition']
        for key in [k for k in REPORTS if k.startswith(('inventory_', 'purchase_'))]:
            definition = Definition.search([('key', '=', key)])
            if not definition.is_available:
                continue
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
                        for direction in ('asc', 'desc'):
                            self.engine.run_report(key, filters, 0, 5, f"{col['sortable']} {direction}")

    # ------------------------------------------------------------------
    # Stock
    # ------------------------------------------------------------------
    @requires('stock.quant')
    def test_stock_reports_match_quants(self):
        if 'stock.quant' not in self.env:
            self.skipTest("stock not installed")
        [(qty,)] = self.env['stock.quant']._read_group(self.internal_quant_domain(), [], ['quantity:sum'])
        value = self.stock_value()
        for key in ('inventory_current_stock_report', 'inventory_product_wise_stock', 'inventory_warehouse_wise_stock'):
            result = self.run_all(key)
            qty_key = 'quantity' if key == 'inventory_current_stock_report' else 'qty'
            self.assertAlmostEqual(result['totals'][qty_key], qty or 0.0, places=3, msg=key)
            self.assertAlmostEqual(sum(r[qty_key] for r in result['rows']), qty or 0.0, places=3, msg=key)
            self.assertAlmostEqual(result['totals']['value'], value, places=2, msg=key)

    @requires('stock.quant')
    def test_valuation_today_equals_stock_value(self):
        if 'total_value' not in self.env['product.product']._fields:
            self.skipTest("stock_account not installed")
        result = self.run_all('inventory_stock_valuation', {'period': 'this_month'})
        self.assertAlmostEqual(self.kpi(result, 'value'), self.stock_value(), places=2)

    @requires('stock.move')
    def test_movements_partition_and_match_moves(self):
        if 'stock.move' not in self.env:
            self.skipTest("stock not installed")
        Move = self.env['stock.move']
        domain = [('state', '=', 'done'), ('company_id', 'in', self.ctx.companies.ids)] + self.ctx.date_domain('date')
        [(value,)] = Move._read_group(domain, [], ['value:sum_currency'])
        history = self.run_all('inventory_stock_movement_history')
        self.assertAlmostEqual(history['totals']['value'], value or 0.0, places=2)
        stock_in = self.run_all('inventory_stock_in_report')
        stock_out = self.run_all('inventory_stock_out_report')
        adjust = self.run_all('inventory_inventory_adjustment_report')
        [(scrap,)] = Move._read_group(domain + [('is_scrap', '=', True)], [], ['value:sum_currency'])
        # history = in - out (shown positive) + adjustments + scrap; internal moves carry no value
        self.assertAlmostEqual(stock_in['totals']['value'] - stock_out['totals']['value'] + adjust['totals']['value']
                               + (scrap or 0.0), value or 0.0, places=2)

    @requires('stock.picking')
    def test_internal_transfer_appears_and_keeps_stock(self):
        if 'stock.picking' not in self.env:
            self.skipTest("stock not installed")
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        quant = self.env['stock.quant'].search([('location_id', '=', warehouse.lot_stock_id.id), ('quantity', '>', 2),
                                                ('reserved_quantity', '=', 0), ('lot_id', '=', False)], limit=1)
        if not quant:
            self.skipTest("no free stock to move")
        destination = self.env['stock.location'].create({'name': 'Afk test shelf', 'location_id': warehouse.lot_stock_id.id})
        before = self.run_all('inventory_internal_transfer_report', {'period': 'this_month'})
        stock_before = self.run_all('inventory_current_stock_report')['totals']['quantity']
        picking = self.env['stock.picking'].create({
            'picking_type_id': warehouse.int_type_id.id,
            'location_id': warehouse.lot_stock_id.id, 'location_dest_id': destination.id,
            'move_ids': [Command.create({'product_id': quant.product_id.id, 'product_uom_qty': 2,
                                         'location_id': warehouse.lot_stock_id.id, 'location_dest_id': destination.id})],
        })
        picking.action_confirm()
        picking.action_assign()
        picking.move_ids.quantity = 2
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(picking.state, 'done')
        after = self.run_all('inventory_internal_transfer_report', {'period': 'this_month'})
        self.assertEqual(after['count'], before['count'] + 1)
        self.assertAlmostEqual(after['totals']['product_qty'], before['totals']['product_qty'] + 2, places=3)
        self.assertAlmostEqual(self.run_all('inventory_current_stock_report')['totals']['quantity'], stock_before, places=3)

    @requires('stock.warehouse.orderpoint')
    def test_low_stock_rows_are_below_minimum(self):
        if 'stock.warehouse.orderpoint' not in self.env:
            self.skipTest("stock not installed")
        result = self.run_all('inventory_low_stock_report', {})
        for row in result['rows']:
            self.assertLess(row['forecast'], row['min'])
        points = self.env['stock.warehouse.orderpoint'].search([('company_id', 'in', self.ctx.companies.ids),
                                                                ('trigger', 'in', ('auto', 'manual'))])
        self.assertEqual(result['count'], len(points.filtered(lambda p: p.qty_forecast < p.product_min_qty)))

    @requires('stock.quant', 'purchase.report', 'account.move')
    def test_values_hidden_without_valuation_access(self):
        user = self.env['res.users'].create({
            'name': 'Reporting Inventory', 'login': 'afk_reporting_inventory',
            'group_ids': [Command.set([self.env.ref('stock.group_stock_user').id,
                                       self.env.ref('afkary_advanced_reports.group_reporting_inventory').id])],
        })
        engine = self.env['afkary.report.engine'].with_user(user)
        result = engine.run_report('inventory_current_stock_report', {})
        self.assertNotIn('value', [c['key'] for c in result['columns']])
        self.assertNotIn('value', [k['key'] for k in result['kpis']])
        valuation = engine.run_report('inventory_stock_valuation', self.filters)
        self.assertFalse(valuation['rows'])
        with self.assertRaises(AccessError):  # finance-only report
            engine.run_report('purchase_supplier_payment_report', self.filters)

    # ------------------------------------------------------------------
    # Purchase
    # ------------------------------------------------------------------
    @requires('purchase.report')
    def test_purchases_match_purchase_analysis(self):
        if 'purchase.report' not in self.env:
            self.skipTest("purchase not installed")
        domain = ([('state', 'not in', ('draft', 'sent', 'cancel'))] + self.ctx.company_domain()
                  + self.ctx.date_domain('date_approve'))
        [(untaxed, orders)] = self.ctx.env['purchase.report']._read_group(domain, [], ['untaxed_total:sum', 'order_id:count_distinct'])
        for key in ('purchase_daily_purchase_report', 'purchase_monthly_purchase_report', 'purchase_supplier_wise_purchase',
                    'purchase_product_wise_purchase', 'purchase_purchase_by_branch', 'purchase_purchase_by_product_category',
                    'purchase_purchase_trend_analysis'):
            result = self.run_all(key)
            self.assertAlmostEqual(result['totals']['untaxed'], untaxed or 0.0, places=2, msg=key)
            self.assertAlmostEqual(sum(r['untaxed'] for r in result['rows']), untaxed or 0.0, places=2, msg=key)
        details = self.run_all('purchase_purchase_order_details')
        self.assertEqual(self.kpi(details, 'orders'), orders)

    @requires('purchase.order.line')
    def test_pending_lines_are_not_fully_received(self):
        if 'purchase.order.line' not in self.env:
            self.skipTest("purchase not installed")
        result = self.run_all('purchase_pending_purchase_orders', {})
        lines = self.env['purchase.order.line'].browse([r['id'] for r in result['rows']])
        for line in lines:
            self.assertEqual(line.order_id.state, 'purchase')
            self.assertLess(line.qty_received, line.product_qty)

    @requires('purchase.report', 'account.move')
    def test_purchase_returns_match_credit_notes(self):
        if 'account.move' not in self.env:
            self.skipTest("account not installed")
        refunds = self.ctx.env['account.move'].search([('move_type', '=', 'in_refund'), ('state', '=', 'posted')]
                                                      + self.ctx.company_domain() + self.ctx.date_domain('invoice_date', is_datetime=False))
        result = self.run_all('purchase_purchase_return_report')
        self.assertEqual(self.kpi(result, 'credit_notes'), len(refunds))
        expected = sum(self.ctx.to_currency(m.amount_untaxed_signed, m.company_id) for m in refunds)
        self.assertAlmostEqual(self.kpi(result, 'price_subtotal'), expected, places=2)

    @requires('account.move', 'purchase.report')
    def test_supplier_ledger_balances_and_payment(self):
        if 'account.payment.register' not in self.env:
            self.skipTest("account not installed")
        AML = self.ctx.env['account.move.line']
        payable = [('account_id.account_type', '=', 'liability_payable'), ('parent_state', '=', 'posted'),
                   ('partner_id', '!=', False)] + self.ctx.company_domain()
        filters = {'period': 'this_month'}
        ctx = ReportContext(self.engine.env, filters)
        [(balance,)] = AML._read_group(payable + [('date', '<=', ctx.date_to)], [], ['balance:sum_currency'])
        before = self.run_all('purchase_supplier_payment_report', filters)
        self.assertAlmostEqual(before['totals']['closing'], -(balance or 0.0), places=2)
        for row in before['rows']:
            self.assertAlmostEqual(row['closing'], row['opening'] + row['invoiced'] - row['credited'] - row['settled'], places=2)
        bill = self.env['account.move'].search([('move_type', '=', 'in_invoice'), ('state', '=', 'posted'),
                                                ('payment_state', 'in', ('not_paid', 'partial')),
                                                ('company_id', '=', self.env.company.id)], limit=1)
        if not bill:
            return
        self.env['account.payment.register'].with_context(active_model='account.move', active_ids=bill.ids).create({
            'payment_date': fields.Date.context_today(self.admin)})._create_payments()
        after = self.run_all('purchase_supplier_payment_report', filters)
        self.assertGreater(after['totals']['settled'], before['totals']['settled'])
        self.assertAlmostEqual(after['totals']['closing'], before['totals']['closing'] - (after['totals']['settled'] - before['totals']['settled']), places=2)

    @requires('stock.quant')
    def test_expiry_report(self):
        if 'expiration_date' not in self.env['stock.quant']._fields:
            self.skipTest("product_expiry not installed")
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        product = self.env['product.product'].create({
            'name': 'Afk perishable', 'is_storable': True, 'tracking': 'lot', 'use_expiration_date': True,
            'standard_price': 4.0,
        })
        now = fields.Datetime.now()
        expired = self.env['stock.lot'].create({'name': 'AFK-EXP', 'product_id': product.id,
                                                'expiration_date': now - timedelta(days=3)})
        soon = self.env['stock.lot'].create({'name': 'AFK-SOON', 'product_id': product.id,
                                             'expiration_date': now + timedelta(days=10)})
        later = self.env['stock.lot'].create({'name': 'AFK-LATER', 'product_id': product.id,
                                              'expiration_date': now + timedelta(days=200)})
        Quant = self.env['stock.quant']
        for lot, qty in ((expired, 5), (soon, 7), (later, 9)):
            Quant._update_available_quantity(product, warehouse.lot_stock_id, qty, lot_id=lot)
        filters = {'product_ids': [product.id]}
        default = self.engine.run_report('inventory_expiry_report', filters)
        self.assertEqual(sorted(r['lot_id'] for r in default['rows']), ['AFK-EXP', 'AFK-SOON'])
        self.assertEqual(self.kpi(default, 'expired'), 1)
        self.assertEqual(self.kpi(default, 'expired_qty'), 5)
        self.assertEqual(self.kpi(default, 'soon'), 1)
        statuses = {r['lot_id']: r['status'] for r in default['rows']}
        self.assertEqual(statuses['AFK-EXP'], 'Expired')
        everything = self.engine.run_report('inventory_expiry_report', dict(filters, window='all'))
        self.assertEqual(everything['count'], 3)
        self.assertAlmostEqual(everything['totals']['quantity'], 21)
        only_expired = self.engine.run_report('inventory_expiry_report', dict(filters, window='expired'))
        self.assertEqual([r['lot_id'] for r in only_expired['rows']], ['AFK-EXP'])
