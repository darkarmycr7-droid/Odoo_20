""" Generic report shapes shared by most reports.

* GroupedReport - one row per group of a read_group (customer, product, day,
  hour...), measures aggregated in the database, server-side paging and
  sorting, optional comparison with the previous period and share of total.
* DetailReport  - one row per record (order line, credit note line...),
  paged with search_read, totals aggregated in the database.

Both read through ``self.env`` (the caller's environment): access rights and
record rules apply, and nothing is loaded beyond the current page.
"""
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tools.translate import LazyTranslate

from .period import tr
from .registry import BaseReport, growth

_lt = LazyTranslate(__name__)

STEP = {
    'day': relativedelta(days=1), 'week': relativedelta(weeks=1), 'month': relativedelta(months=1),
    'quarter': relativedelta(months=3), 'year': relativedelta(years=1),
}


class M:
    """ A measure (column) of a report.

    agg:    read_group aggregate ('price_subtotal:sum') or None for derived
    derive: callable(values: dict) -> value, for derived measures
    kind:   monetary | float | integer | percent | date | datetime | char
    kpi:    shown as a KPI card (with comparison to the previous period)
    """
    __slots__ = ('key', 'label', 'agg', 'kind', 'total', 'derive', 'kpi', 'higher_is_better', 'sign', 'sortable')

    def __init__(self, key, label, agg=None, kind='monetary', total=True, derive=None, kpi=False,
                 higher_is_better=True, sign=1, sortable=True):
        self.key, self.label, self.agg, self.kind = key, label, agg, kind
        self.total, self.derive, self.kpi, self.higher_is_better = total, derive, kpi, higher_is_better
        self.sign = sign            # -1: stored negative (stock out value), shown positive
        self.sortable = sortable    # False for aggregates the database cannot order by


def ratio(numerator, denominator, factor=1.0):
    return (numerator or 0.0) / denominator * factor if denominator else None


def column(key, label, kind, total=False, sortable=None):
    return {'key': key, 'label': label, 'type': kind, 'total': total, 'sortable': sortable}


class GroupedReport(BaseReport):
    model = None
    groupby = None
    group_label = _lt("Group")
    empty_label = _lt("Undefined")
    sort_key = None              # measure key ordering the groups (desc) by default
    chronological = False        # time groups: default order by the group, ascending
    top = None                   # keep only the first N groups (Top 100 reports)
    compare = False              # previous-period value + growth per group
    share = False                # share of the total per group
    rank = False
    chart_type = 'hbar'
    chart_limit = 10
    drill_model = None
    drill_views = ('list', 'pivot')
    notes = ()

    # -- to implement / override --------------------------------------
    def domain(self, previous=False):
        raise NotImplementedError

    def get_groupby(self):
        return self.groupby

    def get_measures(self):
        raise NotImplementedError

    def get_group_label(self):
        return tr(self.env, self.group_label)

    def get_notes(self):
        return [tr(self.env, note) for note in self.notes]

    # -- helpers ------------------------------------------------------
    @property
    def group_field(self):
        return self.get_groupby().split(':')[0]

    @property
    def granularity(self):
        parts = self.get_groupby().split(':')
        return parts[1] if len(parts) > 1 else None

    def read_group(self, domain, groupby, aggregates, **kwargs):
        return self.env[self.model]._read_group(domain, groupby, aggregates, **kwargs)

    def values(self, measures, raw):
        """ dict key -> value for aggregate measures (raw: aggregate values in order), then derived. """
        result = {}
        aggs = [m for m in measures if m.agg]
        for measure, value in zip(aggs, raw):
            if (value is None or value is False) and measure.kind in ('integer', 'float', 'monetary'):
                value = 0
            if measure.sign == -1 and isinstance(value, (int, float)):
                value = -value
            result[measure.key] = value
        for measure in measures:
            if measure.derive:
                result[measure.key] = measure.derive(result)
        return result

    def format_group(self, value):
        """ (id, label) of a group value. """
        if hasattr(value, '_name'):  # recordset
            return (value.id or False), (value.display_name if value else tr(self.env, self.empty_label))
        if isinstance(value, datetime):
            value = value.date()
        if isinstance(value, date):
            return str(value), self.date_label(value)
        if self.granularity == 'hour_number' and isinstance(value, (int, float)):
            value = int(value)  # read_group returns the hour as a float
            return value, f"{value:02d}:00 – {value:02d}:59"
        if value is False or value is None:
            return False, tr(self.env, self.empty_label)
        field = self.env[self.model]._fields.get(self.group_field)
        if field is not None and field.type == 'selection':
            return value, dict(field._description_selection(self.env)).get(value, value)
        return value, str(value)

    def date_label(self, start):
        gran = self.granularity
        if gran == 'day':
            return start.strftime('%a %d %b %Y')
        if gran == 'week':
            end = start + STEP['week'] - timedelta(days=1)
            return f"{start.strftime('%d %b')} – {end.strftime('%d %b %Y')}"
        if gran == 'month':
            return start.strftime('%B %Y')
        if gran == 'quarter':
            return f"Q{(start.month - 1) // 3 + 1} {start.year}"
        if gran == 'year':
            return start.strftime('%Y')
        return str(start)

    def drill_domain(self, value):
        """ Domain restricting the report domain to one group, or None if not drillable. """
        field, gran = self.group_field, self.granularity
        if hasattr(value, '_name'):
            return [(field, '=', value.id or False)]
        if gran in STEP and isinstance(value, (date, datetime)):
            start = value.date() if isinstance(value, datetime) else value
            end = start + STEP[gran] - timedelta(days=1)
            is_datetime = self.env[self.model]._fields[field].type == 'datetime'
            return self.ctx.date_domain(field, is_datetime=is_datetime,
                                        date_from=max(start, self.ctx.date_from), date_to=min(end, self.ctx.date_to))
        if gran:
            return None
        return [(field, '=', value)]

    def drill_action(self, label, value):
        extra = self.drill_domain(value)
        if extra is None:
            return None
        return self.act_window(f"{self.title_str}: {label}", self.drill_model or self.model,
                               self.domain() + extra, views=self.drill_views)

    @property
    def title_str(self):
        return tr(self.env, self.title)

    def resolve_order(self, order, measures):
        """ Validate a client order 'key asc|desc' into a read_group order. """
        groupby = self.get_groupby()
        default_key = 'group' if self.chronological else (self.sort_key or next(m.key for m in measures if m.agg and m.sortable))
        default_dir = 'asc' if self.chronological else 'desc'
        key, direction = default_key, default_dir
        if order:
            parts = order.split()
            if len(parts) == 2 and parts[1] in ('asc', 'desc'):
                key, direction = parts
        by_key = {m.key: m for m in measures if m.agg and m.sortable}
        if key not in by_key and key != 'group':
            key, direction = default_key, default_dir
        if key == 'group':
            return f"{groupby} {direction}", f"{key} {direction}"
        measure = by_key[key]
        db_direction = direction
        if measure.sign == -1:  # shown with the opposite sign: largest shown = smallest stored
            db_direction = 'asc' if direction == 'desc' else 'desc'
        return f"{measure.agg} {db_direction}", f"{key} {direction}"

    # -- main ---------------------------------------------------------
    def compute(self, offset, limit, order):
        env = self.env
        measures = self.get_measures()
        aggs = [m.agg for m in measures if m.agg]
        groupby = self.get_groupby()
        domain = self.domain()

        rg_order, effective_order = self.resolve_order(order, measures)
        group_count = len(self.read_group(domain, [groupby], ['__count']))
        count = min(group_count, self.top) if self.top else group_count
        page_limit = max(0, min(limit, count - offset)) if self.top else limit

        groups = self.read_group(domain, [groupby], aggs, offset=offset, limit=page_limit, order=rg_order) \
            if page_limit else []
        [totals_raw] = self.read_group(domain, [], aggs)
        totals = self.values(measures, totals_raw)
        [prev_raw] = self.read_group(self.domain(previous=True), [], aggs)
        prev_totals = self.values(measures, prev_raw)

        sort_measure = next((m for m in measures if m.key == self.sort_key), None) or next(m for m in measures if m.agg)
        previous_by_group = {}
        if self.compare and groups:
            prev_domain = self.domain(previous=True)
            if hasattr(groups[0][0], '_name'):
                ids = [g[0].id for g in groups if g[0]]
                prev_domain = prev_domain + ['|', (self.group_field, 'in', ids), (self.group_field, '=', False)]
            for value, prev_value in self.read_group(prev_domain, [groupby], [sort_measure.agg]):
                previous_by_group[self.format_group(value)[0]] = (prev_value or 0.0) * sort_measure.sign

        rows = []
        for index, (value, *raw) in enumerate(groups):
            gid, label = self.format_group(value)
            row = {'id': str(gid), 'group': label, **self.values(measures, raw)}
            if self.rank:
                row['rank'] = offset + index + 1
            if self.share:
                row['share'] = ratio(row[sort_measure.key], totals.get(sort_measure.key), 100.0)
            if self.compare:
                prev = previous_by_group.get(gid, 0.0)
                row['previous'] = prev
                row['growth'] = growth(row[sort_measure.key], prev)
            row['_drill'] = self.drill_action(label, value)
            rows.append(row)

        columns = []
        if self.rank:
            columns.append(column('rank', '#', 'integer'))
        columns.append(column('group', self.get_group_label(), 'char', sortable='group'))
        for measure in measures:
            columns.append(column(measure.key, tr(env, measure.label), measure.kind,
                                  total=measure.total, sortable=measure.key if measure.agg and measure.sortable else None))
        if self.share:
            columns.append(column('share', env._("Share"), 'percent'))
        if self.compare:
            columns.append(column('previous', env._("Previous period"), sort_measure.kind))
            columns.append(column('growth', env._("Growth"), 'percent'))

        return {
            'kpis': self.kpis(measures, totals, prev_totals),
            'charts': self.charts(measures, rows, domain, groupby, sort_measure),
            'columns': columns,
            'rows': rows,
            'totals': {m.key: totals[m.key] for m in measures if m.total},
            'count': count,
            'order': effective_order,
            'notes': self.get_notes() + ([env._("Totals and shares cover every group, not only the top %s.", self.top)]
                                         if self.top and group_count > self.top else []),
        }

    def kpis(self, measures, totals, prev_totals):
        return [{
            'key': m.key, 'label': tr(self.env, m.label), 'unit': 'number' if m.kind == 'integer' else m.kind,
            'value': totals.get(m.key), 'previous': prev_totals.get(m.key),
            'growth': growth(totals.get(m.key) or 0.0, prev_totals.get(m.key)) if m.kind != 'percent' else None,
            'comparable': True, 'higher_is_better': m.higher_is_better,
        } for m in measures if m.kpi]

    def charts(self, measures, rows, domain, groupby, sort_measure):
        if self.chronological:
            data = self.read_group(domain, [groupby], [sort_measure.agg], order=f'{groupby} asc')
            labels = [self.format_group(value)[1] for value, _v in data]
            values = [(v or 0.0) * sort_measure.sign for _value, v in data]
            kind = 'bar'
        else:
            top_rows = sorted(rows, key=lambda r: -(r.get(sort_measure.key) or 0.0))[:self.chart_limit]
            labels = [r['group'] for r in top_rows]
            values = [r.get(sort_measure.key) or 0.0 for r in top_rows]
            kind = self.chart_type
        if not labels:
            return []
        title = tr(self.env, sort_measure.label)
        return [{
            'key': 'main', 'title': title if self.chronological else self.env._("%(measure)s by %(group)s (top %(n)s on this page)",
                                                                           measure=title, group=self.get_group_label().lower(), n=len(labels)),
            'subtitle': self.ctx.period_label, 'type': kind, 'unit': 'number' if sort_measure.kind == 'integer' else sort_measure.kind,
            'labels': labels, 'datasets': [{'label': title, 'data': values, 'slot': 1}],
        }]


class DetailReport(BaseReport):
    """ Record lines. ``fields_spec``: list of (key, label, kind, total) where key is a
    field of ``model``; ``derived``: list of (key, label, kind, total, callable(row)). """
    model = None
    fields_spec = ()
    derived = ()
    default_order = 'id desc'
    currency_field = None        # per-row currency (rows are not converted)
    negate = ()                  # keys shown with the opposite sign (credit notes, refunds)
    kpi_measures = ()            # (key, label, aggregate, kind, higher_is_better)
    extra_fields = ()            # read but not displayed (e.g. to build the drill-down)
    notes = ()

    def domain(self, previous=False):
        raise NotImplementedError

    def record_action(self, row):
        return {
            'type': 'ir.actions.act_window', 'res_model': self.model, 'res_id': row['id'],
            'views': [[False, 'form']], 'target': 'current',
        }

    def get_fields_spec(self):
        return self.fields_spec

    def sortable(self, key):
        field = self.env[self.model]._fields.get(key)
        return key if field is not None and field.store and field.type not in ('one2many', 'many2many') else None

    def compute(self, offset, limit, order):
        env = self.env
        Model = env[self.model]
        spec = self.get_fields_spec()
        domain = self.domain()

        order_sql, effective = self.default_order, None
        if order:
            parts = order.split()
            if len(parts) == 2 and parts[1] in ('asc', 'desc') and self.sortable(parts[0]) \
                    and parts[0] in {s[0] for s in spec}:
                order_sql, effective = f"{parts[0]} {parts[1]}, id desc", order

        read_fields = [s[0] for s in spec] + list(self.extra_fields) + ([self.currency_field] if self.currency_field else [])
        count = Model.search_count(domain)
        records = Model.search_read(domain, read_fields, offset=offset, limit=limit, order=order_sql)

        rows = []
        for rec in records:
            row = {'id': rec['id']}
            for key, _label, kind, _total in spec:
                value = rec[key]
                if isinstance(value, (list, tuple)) and len(value) == 2:  # many2one
                    value = value[1]
                elif kind in ('date', 'datetime') and value:
                    value = fields.Datetime.to_string(value) if kind == 'datetime' else fields.Date.to_string(value)
                if key in self.negate and isinstance(value, (int, float)):
                    value = -value
                row[key] = value
            if self.currency_field and rec.get(self.currency_field):
                row['_currency_id'] = rec[self.currency_field][0]
            for key, _label, _kind, _total, func in self.derived:
                row[key] = func(row)
            row['_drill'] = self.record_action(rec)
            rows.append(row)

        total_keys = [s[0] for s in spec if s[3]]
        totals = {}
        if total_keys:
            aggs = [f"{key}:{self.total_aggregate(key)}" for key in total_keys]
            [raw] = Model._read_group(domain, [], aggs)
            totals = {key: (-(v or 0.0) if key in self.negate else (v or 0.0)) for key, v in zip(total_keys, raw)}
        for key, _label, _kind, total, func in self.derived:
            if total:
                totals[key] = func(totals)

        columns = [column(key, tr(env, label), kind, total=total, sortable=self.sortable(key))
                   for key, label, kind, total in spec]
        columns += [column(key, tr(env, label), kind, total=total) for key, label, kind, total, _f in self.derived]
        return {
            'kpis': self.kpis(),
            'charts': self.charts(),
            'columns': columns,
            'rows': rows,
            'totals': totals,
            'count': count,
            'order': effective or self.default_order.split(',')[0].strip(),
            'notes': [tr(env, n) for n in self.notes],
        }

    def total_aggregate(self, key):
        field = self.env[self.model]._fields[key]
        return 'sum_currency' if field.type == 'monetary' and self.converts_currency(field) else 'sum'

    def converts_currency(self, field):
        """ Monetary fields already consolidated by Odoo (sale.report) must not be converted twice. """
        return True

    def kpi_values(self, previous=False):
        if not self.kpi_measures:
            return {}
        aggs = [agg for _k, _l, agg, _kind, _h in self.kpi_measures]
        [raw] = self.env[self.model]._read_group(self.domain(previous=previous), [], aggs)
        return {key: (v or 0.0) for (key, *_rest), v in zip(self.kpi_measures, raw)}

    def kpis(self):
        current, previous = self.kpi_values(), self.kpi_values(previous=True)
        return [{
            'key': key, 'label': tr(self.env, label), 'unit': 'number' if kind == 'integer' else kind,
            'value': self.kpi_sign(key, current.get(key)), 'previous': self.kpi_sign(key, previous.get(key)),
            'growth': growth(self.kpi_sign(key, current.get(key)), self.kpi_sign(key, previous.get(key))),
            'comparable': True, 'higher_is_better': higher,
        } for key, label, _agg, kind, higher in self.kpi_measures]

    def kpi_sign(self, key, value):
        return -value if (key in self.negate and value) else value

    def charts(self):
        return []


def sum_by_company(ctx, model, domain, groupby, aggregate, valued=False):
    """ {group key tuple: amount in the report currency} of a monetary aggregate
    expressed in each company's own currency (stock values), summed per company
    and converted. ``valued``: compute in each company's environment, which
    stock valuation needs (Odoo values a quant only for the active company). """
    result = {}
    for company in ctx.companies:
        Model = ctx.env[model].with_company(company) if valued else ctx.env[model]
        for *keys, amount in Model._read_group(domain + [('company_id', '=', company.id)], groupby, [aggregate]):
            key = tuple(keys)
            result[key] = result.get(key, 0.0) + ctx.to_currency(amount or 0.0, company)
    return result


def require_field(env, model, field):
    if model not in env or field not in env[model]._fields:
        raise UserError(env._("This report needs the field %(field)s on %(model)s.", field=field, model=model))
