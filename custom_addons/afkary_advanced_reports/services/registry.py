""" Report registry and base class.

A report is a small Python class registered under a unique ``key``. The same
class feeds the screen, and later the PDF/XLSX exports and scheduled emails,
so all outputs always carry the same figures.

A report returns plain data (numbers unformatted, plus a currency id); the
client formats them.
"""
from odoo import fields
from odoo.exceptions import AccessError
from odoo.tools.misc import format_datetime
from odoo.tools.translate import LazyTranslate

from .period import tr

_lt = LazyTranslate(__name__)

REPORTS = {}


def register(cls):
    if cls.key in REPORTS:
        raise ValueError(f"Duplicate report key {cls.key!r}")
    REPORTS[cls.key] = cls
    return cls


# ----------------------------------------------------------------------
# Filters a report may offer. 'model' filters are record pickers; the
# picker is only offered when its model is installed.
# ----------------------------------------------------------------------
FILTERS = {
    'period': {'type': 'period', 'label': _lt("Period")},
    'company': {'type': 'many2one', 'field': 'company_ids', 'label': _lt("Company"), 'model': 'res.company',
                'domain': [('parent_id', '=', False)]},
    'branch': {'type': 'many2one', 'field': 'branch_ids', 'label': _lt("Branch"), 'model': 'res.company',
               'domain': [('parent_id', '!=', False)]},
    'warehouse': {'type': 'many2one', 'field': 'warehouse_ids', 'label': _lt("Warehouse"), 'model': 'stock.warehouse'},
    'customer': {'type': 'many2one', 'field': 'partner_ids', 'label': _lt("Customer"), 'model': 'res.partner'},
    'supplier': {'type': 'many2one', 'field': 'supplier_ids', 'label': _lt("Supplier"), 'model': 'res.partner'},
    'product': {'type': 'many2one', 'field': 'product_ids', 'label': _lt("Product"), 'model': 'product.product'},
    'category': {'type': 'many2one', 'field': 'categ_ids', 'label': _lt("Product Category"), 'model': 'product.category'},
    'salesperson': {'type': 'many2one', 'field': 'user_ids', 'label': _lt("Salesperson"), 'model': 'res.users',
                    'domain': [('share', '=', False)]},
    'cashier': {'type': 'many2one', 'field': 'cashier_ids', 'label': _lt("Cashier"), 'model': 'res.users',
                'domain': [('share', '=', False)]},
    'department': {'type': 'many2one', 'field': 'department_ids', 'label': _lt("Department"), 'model': 'hr.department'},
    'payment_method': {'type': 'many2one', 'field': 'payment_method_ids', 'label': _lt("Payment Method"),
                       'model': 'pos.payment.method'},
    'pos_config': {'type': 'many2one', 'field': 'pos_config_ids', 'label': _lt("Point of Sale"), 'model': 'pos.config'},
    'journal': {'type': 'many2one', 'field': 'journal_ids', 'label': _lt("Journal"), 'model': 'account.journal'},
    'state': {'type': 'selection', 'field': 'state', 'label': _lt("Status")},
    'channel': {'type': 'selection', 'field': 'channel', 'label': _lt("Sales Channel")},
    'dimension': {'type': 'selection', 'field': 'dimension', 'label': _lt("Group by")},
    'only_diff': {'type': 'selection', 'field': 'only_diff', 'label': _lt("Sessions")},
    'account': {'type': 'many2one', 'field': 'account_ids', 'label': _lt("Account"), 'model': 'account.account'},
    'move_state': {'type': 'selection', 'field': 'move_state', 'label': _lt("Entries")},
    'move_kind': {'type': 'selection', 'field': 'move_kind', 'label': _lt("Movement Type")},
    'window': {'type': 'selection', 'field': 'window', 'label': _lt("Look-back")},
    'availability': {'type': 'selection', 'field': 'availability', 'label': _lt("Availability")},
    'employee': {'type': 'many2one', 'field': 'employee_ids', 'label': _lt("Employee"), 'model': 'hr.employee'},
    'approval': {'type': 'selection', 'field': 'approval', 'label': _lt("Status")},
    'buyer': {'type': 'many2one', 'field': 'user_ids', 'label': _lt("Buyer"), 'model': 'res.users',
              'domain': [('share', '=', False)]},
}


def growth(current, previous):
    """ Growth in percent, or None when there is no meaningful base: no
    previous figure, or a change of sign (e.g. net credit notes last period),
    where a percentage would mislead. """
    if not previous or current is None:
        return None
    if (previous < 0 < current) or (current < 0 < previous):
        return None
    return (current - previous) / abs(previous) * 100.0


def _clean_zeros(payload):
    """ Floating-point residues (1e-12, -0.0) would show as "-0.00": make them a plain zero. """
    def clean(values):
        for key, value in values.items():
            if isinstance(value, float) and abs(value) < 1e-9:
                values[key] = 0.0
    for collection in (payload.get('rows') or [], payload.get('kpis') or []):
        for item in collection:
            clean(item)
    clean(payload.get('totals') or {})


class BaseReport:
    key = None
    title = ""
    required_models = ()
    filters = ('period', 'company', 'branch')
    filter_labels = {}            # per-report label overrides, e.g. {'dimension': _lt("Rank by")}
    page_size = 80
    snapshot = False              # figures are "as of now", not for the selected period

    def __init__(self, ctx):
        self.ctx = ctx
        self.env = ctx.env

    # -- catalog --------------------------------------------------------
    @classmethod
    def missing_models(cls, env):
        return [model for model in cls.required_models if model not in env]

    @classmethod
    def filter_descriptors(cls, env):
        """ Filters to show for this report, resolved for the installed apps. """
        result = []
        has_branches = bool(env['res.company'].search_count([('parent_id', '!=', False), ('id', 'in', env.companies.ids)], limit=1))
        for name in cls.filters:
            spec = dict(FILTERS[name], name=name)
            spec['label'] = tr(env, cls.filter_labels.get(name, spec['label']))
            if spec.get('model') and spec['model'] not in env:
                continue
            if name == 'branch' and not has_branches:
                continue
            if name == 'company' and len(env.companies) < 2:
                continue
            if spec['type'] == 'selection':
                spec['options'] = cls.selection_options(env, name)
                # 'state' may be left empty ("Any"); other selections default to their first option
                spec['allow_empty'] = name == 'state'
                spec['default'] = False if name == 'state' else (spec['options'][0][0] if spec['options'] else False)
            result.append(spec)
        return result

    @classmethod
    def selection_options(cls, env, name):
        return []

    # -- running --------------------------------------------------------
    def run(self, offset=0, limit=None, order=None):
        """ Return the full report payload; subclasses implement compute(). """
        result = {
            'header': self.ctx.header(tr(self.env, self.title)),
            'kpis': [],
            'charts': [],
            'columns': [],
            'rows': [],
            'totals': {},
            'count': 0,
            'offset': offset,
            'limit': limit or self.page_size,
            'notes': [],
        }
        try:
            result.update(self.compute(offset=offset, limit=limit or self.page_size, order=order))
        except AccessError as error:
            # the reporting role opened the report, but Odoo's own access rights refuse the records
            result['notes'] = [self.env._("Your Odoo access rights do not allow reading the records behind this "
                                          "report: %s", error.args[0] if error.args else '')]
        if self.snapshot:
            result['header']['snapshot_label'] = self.snapshot_label()
        _clean_zeros(result)
        return result

    def snapshot_label(self):
        # format_datetime converts the UTC timestamp to the user's time zone itself
        return self.env._("Current position as of %s",
                          format_datetime(self.ctx.base_env, fields.Datetime.now(), dt_format='short'))

    def compute(self, offset, limit, order):
        raise NotImplementedError

    # -- helpers --------------------------------------------------------
    def safe(self, func, *args, default=None, **kwargs):
        """ Run ``func``; an AccessError becomes ``default`` (figure restricted). """
        try:
            return func(*args, **kwargs)
        except AccessError:
            return default

    def total(self, model, domain, aggregate):
        """ Single aggregate (e.g. 'price_subtotal:sum_currency') over a domain. """
        [(value,)] = self.env[model]._read_group(domain, [], [aggregate])
        return value or 0.0

    def act_window(self, name, model, domain, views=('list',), context=None):
        """ Drill-down action payload (the client opens it with doAction). """
        return {
            'type': 'ir.actions.act_window',
            'name': name,
            'res_model': model,
            'domain': domain,
            'views': [[False, view] for view in views],
            'context': context or {},
            'target': 'current',
        }
