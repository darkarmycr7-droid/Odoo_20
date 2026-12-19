""" Management dashboard: KPI cards and charts.

Definitions (also shown to the user as each card's "source" line):

* Total Sales      untaxed, confirmed sales orders + POS orders (not draft /
                   quotation / cancelled), by order date. Same figure as the
                   Sales Analysis report with its "Sales Orders" filter.
* Total Purchases  untaxed, confirmed purchase orders, by confirmation date.
* Total Revenue    posted journal items on income accounts, by accounting date.
* Total Expenses   posted journal items on expense accounts, by accounting date.
* Receivables /    open (unreconciled) residual of posted receivable / payable
  Payables         items today - not limited to the period.
* Inventory Value  current value of stock in internal locations (Odoo stock
                   valuation), Inventory managers only.

Each figure needs both the reporting role and Odoo read access to its source;
otherwise the card says "Restricted" instead of guessing.
"""
from dateutil.relativedelta import relativedelta

from odoo.exceptions import AccessError
from odoo.tools.translate import LazyTranslate

from .period import tr
from .generic import sum_by_company
from .registry import BaseReport, growth, register

_lt = LazyTranslate(__name__)

GROUP = 'afkary_advanced_reports.group_reporting_%s'
SALE_EXCLUDED_STATES = ('draft', 'sent', 'cancel')
POS_EXCLUDED_STATES = ('draft', 'cancel')
INCOME_TYPES = ('income', 'income_other')
EXPENSE_TYPES = ('expense', 'expense_depreciation', 'expense_direct_cost')
TOP_N = 10


@register
class Dashboard(BaseReport):
    key = 'dashboard'
    title = _lt("Reporting & Analytics")
    filters = ('period', 'company', 'branch')

    # ------------------------------------------------------------------
    def compute(self, offset, limit, order):
        user = self.ctx.base_env.user
        self.roles = {
            role: user.has_group(GROUP % role)
            for role in ('sales', 'pos', 'inventory', 'finance')
        }
        self.has_sale = 'sale.report' in self.env
        self.has_pos = 'report.pos.order' in self.env
        # with pos_sale installed, sale.report already contains POS lines
        self.sale_report_has_pos = self.has_sale and 'paid' in dict(
            self.env['sale.report']._fields['state'].selection)

        kpis = [
            self._kpi_sales(),
            self._kpi_purchases(),
            self._kpi_revenue(),
            self._kpi_expenses(),
            self._kpi_receivable(),
            self._kpi_payable(),
            self._kpi_products(),
            self._kpi_customers(),
            self._kpi_pos_orders(),
            self._kpi_inventory_value(),
        ]
        charts = [
            self._chart_sales_trend(),
            self._chart_purchase_trend(),
            self._chart_revenue_expenses(),
            self._chart_branch_performance(),
            self._chart_top_products(),
            self._chart_top_customers(),
            self._chart_payment_methods(),
        ]
        notes = []
        if self.ctx.mixed_currencies:
            notes.append(self.env._(
                "The selected companies use different currencies: amounts are converted to %s.",
                self.ctx.currency.name))
        return {
            'kpis': [k for k in kpis if k],
            'charts': [c for c in charts if c],
            'notes': notes,
        }

    # ------------------------------------------------------------------
    # Building blocks
    # ------------------------------------------------------------------
    def _kpi(self, key, label, role, source, func, unit='monetary', comparable=True, drill=None,
             higher_is_better=True):
        """ Evaluate one KPI. ``func(previous)`` returns (value, detail). """
        card = {
            'key': key, 'label': tr(self.env, label), 'unit': unit, 'source': tr(self.env, source),
            'value': None, 'previous': None, 'growth': None, 'detail': None,
            'restricted': False, 'comparable': comparable, 'drill': None,
            'higher_is_better': higher_is_better,
        }
        if not self.roles.get(role):
            return None  # outside the user's reporting roles: not shown at all
        try:
            card['value'], card['detail'] = func(False)
            if comparable:
                card['previous'], _detail = func(True)
                card['growth'] = growth(card['value'], card['previous'])
            card['drill'] = drill() if drill else None
        except AccessError:
            card.update(value=None, previous=None, growth=None, detail=None, restricted=True)
        return card

    def _sale_domain(self, previous=False, pos_lines=None):
        """ sale.report domain. pos_lines: None = all, False = SO only, True = POS only. """
        domain = [('state', 'not in', SALE_EXCLUDED_STATES)]
        if pos_lines is False:
            domain.append(('order_reference', '=like', 'sale.order,%'))
        elif pos_lines is True:
            domain.append(('order_reference', '=like', 'pos.order,%'))
        return domain + self.ctx.company_domain() + self.ctx.date_domain('date', previous=previous)

    def _pos_domain(self, previous=False):
        return ([('state', 'not in', POS_EXCLUDED_STATES)] + self.ctx.company_domain()
                + self.ctx.date_domain('date', previous=previous))

    def _purchase_domain(self, previous=False):
        return ([('state', '=', 'purchase')] + self.ctx.company_domain()
                + self.ctx.date_domain('date_approve', previous=previous))

    def _aml(self):
        """ Journal items with Odoo's consolidation context (income/expense at
        average rate, like the standard financial reports). """
        return self.env['account.move.line'].with_context(
            currency_translation='cta',
            date_from=str(self.ctx.date_from), date_to=str(self.ctx.date_to),
        )

    def _aml_domain(self, account_types, previous=False):
        return ([('parent_state', '=', 'posted'), ('account_type', 'in', account_types)]
                + self.ctx.company_domain() + self.ctx.date_domain('date', is_datetime=False, previous=previous))

    def _sales_split(self, previous):
        """ (sales orders, POS) untaxed totals in report currency. """
        so = pos = 0.0
        if self.has_sale:
            so = self.total('sale.report', self._sale_domain(previous, pos_lines=False), 'price_subtotal:sum')
            if self.sale_report_has_pos:
                pos = self.total('sale.report', self._sale_domain(previous, pos_lines=True), 'price_subtotal:sum')
        if self.has_pos and not self.sale_report_has_pos:
            pos = self.total('report.pos.order', self._pos_domain(previous), 'price_subtotal_excl:sum_currency')
        return so, pos

    # ------------------------------------------------------------------
    # KPIs
    # ------------------------------------------------------------------
    def _kpi_sales(self):
        if not (self.has_sale or self.has_pos):
            return None

        def compute(previous):
            so, pos = self._sales_split(previous)
            detail = [[self.env._("Sales orders"), so], [self.env._("POS"), pos]]
            return so + pos, detail if self.has_sale and self.has_pos else None

        def drill():
            if self.has_sale:
                return self.act_window(self.env._("Sales Analysis"), 'sale.report',
                                       self._sale_domain(), views=('pivot', 'graph', 'list'))
            return self.act_window(self.env._("POS Orders Analysis"), 'report.pos.order',
                                   self._pos_domain(), views=('pivot', 'graph', 'list'))
        role = 'sales' if self.has_sale else 'pos'
        return self._kpi('sales', _lt("Total Sales"), role,
                         _lt("Untaxed; confirmed sales orders + POS orders, by order date"), compute, drill=drill)

    def _kpi_purchases(self):
        if 'purchase.report' not in self.env:
            return None

        def compute(previous):
            return self.total('purchase.report', self._purchase_domain(previous), 'untaxed_total:sum'), None
        return self._kpi('purchases', _lt("Total Purchases"), 'inventory',
                         _lt("Untaxed; confirmed purchase orders, by confirmation date"), compute,
                         drill=lambda: self.act_window(self.env._("Purchase Analysis"), 'purchase.report',
                                                       self._purchase_domain(), views=('pivot', 'graph', 'list')))

    def _kpi_revenue(self):
        if 'account.move.line' not in self.env:
            return None

        def compute(previous):
            return -self.total_aml(INCOME_TYPES, previous) or 0.0, None
        return self._kpi('revenue', _lt("Total Revenue"), 'finance',
                         _lt("Posted journal items on income accounts, by accounting date"), compute,
                         drill=lambda: self._aml_drill(self.env._("Revenue"), INCOME_TYPES))

    def _kpi_expenses(self):
        if 'account.move.line' not in self.env:
            return None

        def compute(previous):
            return self.total_aml(EXPENSE_TYPES, previous), None
        return self._kpi('expenses', _lt("Total Expenses"), 'finance',
                         _lt("Posted journal items on expense accounts, by accounting date"), compute,
                         drill=lambda: self._aml_drill(self.env._("Expenses"), EXPENSE_TYPES),
                         higher_is_better=False)

    def total_aml(self, account_types, previous=False):
        aml = self._aml()
        if previous:
            aml = aml.with_context(date_from=str(self.ctx.prev_from), date_to=str(self.ctx.prev_to))
        [(value,)] = aml._read_group(self._aml_domain(account_types, previous), [], ['consolidation_balance:sum'])
        return value or 0.0

    def _aml_drill(self, name, account_types):
        return self.act_window(name, 'account.move.line', self._aml_domain(account_types),
                               context={'search_default_group_by_account': 1})

    def _open_items_domain(self, account_type):
        return ([('parent_state', '=', 'posted'), ('account_type', '=', account_type),
                 ('reconciled', '=', False)] + self.ctx.company_domain())

    def _kpi_receivable(self):
        if 'account.move.line' not in self.env:
            return None

        def compute(previous):
            return self.total('account.move.line', self._open_items_domain('asset_receivable'),
                              'amount_residual:sum_currency'), None
        return self._kpi('receivable', _lt("Outstanding Receivables"), 'finance',
                         _lt("Open residual of posted customer items, as of today"), compute, comparable=False,
                         drill=lambda: self.act_window(self.env._("Outstanding Receivables"), 'account.move.line',
                                                       self._open_items_domain('asset_receivable'),
                                                       context={'search_default_group_by_partner': 1}))

    def _kpi_payable(self):
        if 'account.move.line' not in self.env:
            return None

        def compute(previous):
            return -self.total('account.move.line', self._open_items_domain('liability_payable'),
                               'amount_residual:sum_currency'), None
        return self._kpi('payable', _lt("Outstanding Payables"), 'finance',
                         _lt("Open residual of posted vendor items, as of today"), compute, comparable=False,
                         drill=lambda: self.act_window(self.env._("Outstanding Payables"), 'account.move.line',
                                                       self._open_items_domain('liability_payable'),
                                                       context={'search_default_group_by_partner': 1}))

    def _kpi_products(self):
        if 'product.template' not in self.env:
            return None
        # visible to any business role
        self.roles['catalog'] = any(self.roles[r] for r in ('sales', 'pos', 'inventory'))
        domain = ['|', ('company_id', '=', False), ('company_id', 'in', self.ctx.companies.ids)]

        def compute(previous):
            return self.env['product.template'].search_count(domain), None
        return self._kpi('products', _lt("Total Products"), 'catalog', _lt("Active products"), compute,
                         unit='number', comparable=False,
                         drill=lambda: self.act_window(self.env._("Products"), 'product.template', domain,
                                                       views=('kanban', 'list', 'form')))

    def _kpi_customers(self):
        if 'customer_rank' not in self.env['res.partner']._fields:  # added by Sales / Invoicing
            return None
        domain = [('customer_rank', '>', 0), '|', ('company_id', '=', False),
                  ('company_id', 'in', self.ctx.companies.ids)]

        def compute(previous):
            new = self.env['res.partner'].search_count(
                domain + self.ctx.date_domain('create_date', previous=previous))
            if previous:
                return new, None
            return self.env['res.partner'].search_count(domain), [[self.env._("New in period"), new]]
        # growth on a stock figure is meaningless: compare new customers instead
        return self._kpi('customers', _lt("Total Customers"), 'sales',
                         _lt("Partners with at least one sale or invoice"), compute, unit='number',
                         comparable=False,
                         drill=lambda: self.act_window(self.env._("Customers"), 'res.partner', domain,
                                                       views=('list', 'kanban', 'form')))

    def _kpi_pos_orders(self):
        if 'pos.order' not in self.env:
            return None
        def domain(previous=False):
            return ([('state', 'not in', POS_EXCLUDED_STATES)] + self.ctx.company_domain()
                    + self.ctx.date_domain('date_order', previous=previous))

        def compute(previous):
            return self.env['pos.order'].search_count(domain(previous)), None
        return self._kpi('pos_orders', _lt("Total POS Orders"), 'pos',
                         _lt("Paid and posted POS orders, refunds included"), compute, unit='number',
                         drill=lambda: self.act_window(self.env._("POS Orders"), 'pos.order', domain(),
                                                       views=('list', 'form')))

    def _kpi_inventory_value(self):
        if 'stock.quant' not in self.env or 'value' not in self.env['stock.quant']._fields:
            return None
        domain = [('location_id.usage', '=', 'internal')] + self.ctx.company_domain()

        def compute(previous):
            # Odoo values a quant only in its own company's environment: sum per company, converted
            return sum_by_company(self.ctx, 'stock.quant', domain, [], 'value:sum', valued=True).get((), 0.0), None
        return self._kpi('inventory_value', _lt("Total Inventory Value"), 'inventory',
                         _lt("Current stock valuation, internal locations"), compute, comparable=False,
                         drill=lambda: self.act_window(self.env._("Inventory Valuation"), 'stock.quant', domain,
                                                       context={'search_default_productgroup': 1}))

    # ------------------------------------------------------------------
    # Charts
    # ------------------------------------------------------------------
    def _months(self):
        """ The 12 calendar months ending with the period's last month. """
        last = self.ctx.date_to.replace(day=1)
        first = last - relativedelta(months=11)
        months = [first + relativedelta(months=i) for i in range(12)]
        end = last + relativedelta(months=1, days=-1)
        return months, first, end

    def _monthly(self, model, domain, date_field, aggregate, env=None):
        records = (env or self.env)[model]
        rows = records._read_group(domain, [f'{date_field}:month'], [aggregate])
        return {month.date().replace(day=1) if hasattr(month, 'date') else month.replace(day=1): value or 0.0
                for month, value in rows if month}

    def _chart(self, key, title, subtitle, kind, labels, datasets, role, unit='monetary', drill=None):
        if not self.roles.get(role):
            return None
        return {'key': key, 'title': tr(self.env, title), 'subtitle': tr(self.env, subtitle), 'type': kind, 'labels': labels,
                'datasets': datasets, 'unit': unit, 'drill': drill}

    def _month_labels(self, months):
        return [m.strftime('%b %Y') for m in months]

    def _chart_sales_trend(self):
        if not (self.has_sale or self.has_pos) or not (self.roles['sales'] or self.roles['pos']):
            return None
        months, first, end = self._months()
        try:
            so = pos = {}
            if self.has_sale:
                base = ([('state', 'not in', SALE_EXCLUDED_STATES)] + self.ctx.company_domain()
                        + self.ctx.date_domain('date', date_from=first, date_to=end))
                so = self._monthly('sale.report', base + [('order_reference', '=like', 'sale.order,%')],
                                   'date', 'price_subtotal:sum')
                if self.sale_report_has_pos:
                    pos = self._monthly('sale.report', base + [('order_reference', '=like', 'pos.order,%')],
                                        'date', 'price_subtotal:sum')
            if self.has_pos and not self.sale_report_has_pos:
                pos = self._monthly('report.pos.order',
                                    [('state', 'not in', POS_EXCLUDED_STATES)] + self.ctx.company_domain()
                                    + self.ctx.date_domain('date', date_from=first, date_to=end),
                                    'date', 'price_subtotal_excl:sum_currency')
        except AccessError:
            return None
        datasets = []
        if self.has_sale:
            datasets.append({'label': self.env._("Sales orders"), 'data': [so.get(m, 0.0) for m in months], 'slot': 1})
        if self.has_pos:
            datasets.append({'label': self.env._("POS"), 'data': [pos.get(m, 0.0) for m in months], 'slot': 2})
        role = 'sales' if self.roles['sales'] else 'pos'
        return self._chart('sales_trend', _lt("Monthly Sales Trend"), _lt("Untaxed, last 12 months"),
                           'line', self._month_labels(months), datasets, role)

    def _chart_purchase_trend(self):
        if 'purchase.report' not in self.env:
            return None
        months, first, end = self._months()
        domain = ([('state', '=', 'purchase')] + self.ctx.company_domain()
                  + self.ctx.date_domain('date_approve', date_from=first, date_to=end))
        try:
            values = self._monthly('purchase.report', domain, 'date_approve', 'untaxed_total:sum')
        except AccessError:
            return None
        return self._chart('purchase_trend', _lt("Purchase Trend"), _lt("Untaxed confirmed purchases, last 12 months"),
                           'bar', self._month_labels(months),
                           [{'label': self.env._("Purchases"), 'data': [values.get(m, 0.0) for m in months], 'slot': 1}],
                           'inventory')

    def _chart_revenue_expenses(self):
        if 'account.move.line' not in self.env:
            return None
        months, first, end = self._months()
        aml = self.env['account.move.line'].with_context(
            currency_translation='cta', date_from=str(first), date_to=str(end))

        def domain(types):
            return ([('parent_state', '=', 'posted'), ('account_type', 'in', types)] + self.ctx.company_domain()
                    + self.ctx.date_domain('date', is_datetime=False, date_from=first, date_to=end))
        try:
            income = self._monthly('account.move.line', domain(INCOME_TYPES), 'date',
                                   'consolidation_balance:sum', env=aml.env)
            expense = self._monthly('account.move.line', domain(EXPENSE_TYPES), 'date',
                                    'consolidation_balance:sum', env=aml.env)
        except AccessError:
            return None
        return self._chart('revenue_expenses', _lt("Revenue vs Expenses"), _lt("Posted entries, last 12 months"),
                           'bar', self._month_labels(months), [
                               {'label': self.env._("Revenue"), 'data': [-income.get(m, 0.0) or 0.0 for m in months], 'slot': 1},
                               {'label': self.env._("Expenses"), 'data': [expense.get(m, 0.0) for m in months], 'slot': 2},
                           ], 'finance')

    def _sales_by(self, groupby):
        """ {record: (sales orders, POS)} untaxed sales in the period grouped by a field
        that exists on sale.report and report.pos.order. """
        result = {}
        if self.has_sale:
            for rec, value in self.env['sale.report']._read_group(
                    self._sale_domain(pos_lines=False), [groupby], ['price_subtotal:sum']):
                result.setdefault(rec, [0.0, 0.0])[0] += value or 0.0
            if self.sale_report_has_pos:
                for rec, value in self.env['sale.report']._read_group(
                        self._sale_domain(pos_lines=True), [groupby], ['price_subtotal:sum']):
                    result.setdefault(rec, [0.0, 0.0])[1] += value or 0.0
        if self.has_pos and not self.sale_report_has_pos:
            for rec, value in self.env['report.pos.order']._read_group(
                    self._pos_domain(), [groupby], ['price_subtotal_excl:sum_currency']):
                result.setdefault(rec, [0.0, 0.0])[1] += value or 0.0
        return result

    def _ranked_sales_chart(self, key, title, groupby, limit=TOP_N):
        if not (self.has_sale or self.has_pos) or not (self.roles['sales'] or self.roles['pos']):
            return None
        try:
            data = self._sales_by(groupby)
        except AccessError:
            return None
        ranked = sorted(((rec, v) for rec, v in data.items() if rec), key=lambda item: -(item[1][0] + item[1][1]))
        ranked = ranked[:limit]
        datasets = []
        if self.has_sale:
            datasets.append({'label': self.env._("Sales orders"), 'data': [v[0] for _r, v in ranked], 'slot': 1})
        if self.has_pos:
            datasets.append({'label': self.env._("POS"), 'data': [v[1] for _r, v in ranked], 'slot': 2})
        role = 'sales' if self.roles['sales'] else 'pos'
        chart = self._chart(key, title, self.env._("Untaxed, %s", self.ctx.period_label.lower()), 'hbar',
                            [rec.display_name for rec, _v in ranked], datasets, role)
        if chart:
            chart['stacked'] = True
            chart['res_ids'] = [rec.id for rec, _v in ranked]
        return chart

    def _chart_branch_performance(self):
        return self._ranked_sales_chart('branch_performance', _lt("Branch-wise Performance"), 'company_id')

    def _chart_top_products(self):
        return self._ranked_sales_chart('top_products', _lt("Top-selling Products"), 'product_id')

    def _chart_top_customers(self):
        return self._ranked_sales_chart('top_customers', _lt("Top Customers"), 'partner_id')

    def _chart_payment_methods(self):
        if 'pos.payment' not in self.env:
            return None
        domain = (self.ctx.company_domain() + self.ctx.date_domain('payment_date')
                  + [('pos_order_id.state', 'not in', POS_EXCLUDED_STATES)])
        try:
            rows = self.env['pos.payment']._read_group(domain, ['payment_method_id'], ['amount:sum_currency'])
        except AccessError:
            return None
        rows = sorted((r for r in rows if r[0]), key=lambda r: -(r[1] or 0.0))
        return self._chart('payment_methods', _lt("Payment Method Distribution"),
                           self.env._("POS payments, %s", self.ctx.period_label.lower()), 'hbar',
                           [method.display_name for method, _v in rows],
                           [{'label': self.env._("Amount"), 'data': [v or 0.0 for _m, v in rows], 'slot': 1}], 'pos')
