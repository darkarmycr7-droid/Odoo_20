""" ReportContext: the validated filters of one report run.

Everything a report needs about "what was asked" lives here: the period and
the comparison period, the companies (company / branch filters intersected
with the companies active in the user's company switcher), the report
currency, and the id lists of the other filters.

The environment is never elevated: reports read through ``ctx.env``, which is
the caller's environment, so Odoo access rights and record rules apply.
"""
from datetime import datetime, time, timedelta

import pytz

from odoo import fields
from odoo.exceptions import UserError
from odoo.tools.misc import format_date

from .period import PERIODS, resolve_period, tr

# Filters whose values are lists of record ids, with the model they point to.
ID_FILTERS = {
    'company_ids': 'res.company',
    'branch_ids': 'res.company',
    'warehouse_ids': 'stock.warehouse',
    'partner_ids': 'res.partner',
    'supplier_ids': 'res.partner',
    'product_ids': 'product.product',
    'categ_ids': 'product.category',
    'user_ids': 'res.users',
    'cashier_ids': 'res.users',
    'employee_ids': 'hr.employee',
    'department_ids': 'hr.department',
    'payment_method_ids': 'pos.payment.method',
    'pos_config_ids': 'pos.config',
    'journal_ids': 'account.journal',
    'account_ids': 'account.account',
}


class ReportContext:

    def __init__(self, env, filters=None):
        filters = dict(filters or {})
        self.raw = filters
        self.base_env = env

        self.companies = self._resolve_companies(env, filters)
        self.env = self._env_for_companies(env, self.companies)
        self.company = self.env.company
        self.currency = self.company.currency_id

        self.tz = pytz.timezone(env.context.get('tz') or env.user.tz or 'UTC')
        self.today = fields.Date.context_today(env.user)
        lang = env['res.lang']._get_data(code=env.user.lang or 'en_US')
        week_start = int(lang.week_start or 1) if lang else 1
        self.period = filters.get('period') or 'this_month'
        if self.period in ('this_fiscal_year', 'last_fiscal_year'):
            self.date_from, self.date_to, self.prev_from, self.prev_to = self._fiscal_period(self.period)
        else:
            self.date_from, self.date_to, self.prev_from, self.prev_to = resolve_period(
                self.period, self.today,
                _to_date(filters.get('date_from')), _to_date(filters.get('date_to')),
                week_start=week_start,
            )
        self.state = filters.get('state') or False
        self.channel = filters.get('channel') or 'all'

    def fiscal_year(self, day):
        """ (start, end) of the fiscal year of the report company containing ``day``. """
        if hasattr(self.company, 'compute_fiscalyear_dates'):
            dates = self.company.compute_fiscalyear_dates(day)
            return dates['date_from'], dates['date_to']
        return day.replace(month=1, day=1), day.replace(month=12, day=31)

    def _fiscal_period(self, key):
        start, end = self.fiscal_year(self.today)
        if key == 'this_fiscal_year':
            prev_start, _prev_end = self.fiscal_year(start - timedelta(days=1))
            return start, self.today, prev_start, prev_start + (self.today - start)
        start, end = self.fiscal_year(start - timedelta(days=1))
        prev_start, prev_end = self.fiscal_year(start - timedelta(days=1))
        return start, end, prev_start, prev_end

    # ------------------------------------------------------------------
    # Companies
    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_companies(env, filters):
        allowed = env.companies
        branch_ids = _clean_ids(filters.get('branch_ids'))
        company_ids = _clean_ids(filters.get('company_ids'))
        if branch_ids:
            selected = allowed.filtered(lambda c: c.id in branch_ids)
            if selected:
                return selected
        if company_ids:
            # a selected company includes its branches
            selected = allowed.filtered(
                lambda c: any(str(cid) in (c.parent_path or '').split('/') for cid in company_ids)
            )
            if selected:
                return selected
        return allowed

    @staticmethod
    def _env_for_companies(env, companies):
        """ Express amounts in the currency of the selected companies.

        Odoo converts multi-currency aggregates to the currency of the active
        company (``sum_currency``, sale/purchase report consolidation). When
        every selected company shares one currency, make one of them the
        active company so totals come out in that currency unconverted;
        otherwise keep the user's active company (amounts are converted to
        its currency, exactly like the standard Odoo pivot views).
        """
        if not companies or env.company in companies:
            return env
        if len(companies.currency_id) != 1:
            return env
        ordered = [companies[0].id] + [cid for cid in env.companies.ids if cid != companies[0].id]
        return env(context=dict(env.context, allowed_company_ids=ordered))

    @property
    def company_env(self):
        """ Environment whose allowed companies are exactly the selected ones (report
        currency company first). Needed by computations that consolidate over
        ``env.companies`` themselves, like stock quantities and valuation. """
        ids = self.env.companies.ids
        first = self.env.company.id if self.env.company in self.companies else self.companies[:1].id
        ordered = [first] + [cid for cid in self.companies.ids if cid != first]
        if not ordered or ordered[0] is False:
            return self.env
        return self.env(context=dict(self.env.context, allowed_company_ids=ordered))

    def to_currency(self, amount, company):
        """ Convert an amount in ``company``'s currency to the report currency at today's rate,
        using the report company's rate table (as Odoo's own consolidated sums do). """
        if not amount or company.currency_id == self.currency:
            return amount or 0.0
        return company.currency_id._convert(amount, self.currency, self.company, self.today)

    def fmt_date(self, day):
        """ A date for labels, in the user's language format. """
        return format_date(self.base_env, day)

    def local_date(self, value):
        """ Local date of a naive UTC datetime. """
        return pytz.utc.localize(value).astimezone(self.tz).date()

    def end_datetime(self, day):
        """ Naive UTC datetime of the last second of local ``day``. """
        return self.utc_start(day + timedelta(days=1)) - timedelta(seconds=1)

    def categ_domain(self, field):
        """ Product category filter, including sub-categories (as Odoo's own search does). """
        ids = self.ids('categ_ids')
        return [(field, 'child_of', ids)] if ids else []

    @property
    def mixed_currencies(self):
        return len(self.companies.currency_id) > 1

    def company_domain(self, field='company_id'):
        return [(field, 'in', self.companies.ids)]

    # ------------------------------------------------------------------
    # Dates
    # ------------------------------------------------------------------
    def utc_start(self, day):
        """ Naive UTC datetime of local midnight at the start of ``day``. """
        local = self.tz.localize(datetime.combine(day, time.min))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    def date_domain(self, field, is_datetime=True, previous=False, date_from=None, date_to=None):
        start = date_from or (self.prev_from if previous else self.date_from)
        end = date_to or (self.prev_to if previous else self.date_to)
        if is_datetime:
            return [(field, '>=', self.utc_start(start)), (field, '<', self.utc_start(end + timedelta(days=1)))]
        return [(field, '>=', start), (field, '<=', end)]

    @property
    def period_label(self):
        return tr(self.env, dict(PERIODS).get(self.period, self.period))

    # ------------------------------------------------------------------
    # Other filters
    # ------------------------------------------------------------------
    def ids(self, key):
        """ Validated id list of an id filter ([] when not set). """
        if key not in ID_FILTERS:
            raise UserError(self.env._("Unknown report filter: %s", key))
        return _clean_ids(self.raw.get(key))

    def in_domain(self, key, field):
        ids = self.ids(key)
        return [(field, 'in', ids)] if ids else []

    def header(self, title):
        user = self.base_env.user
        now = fields.Datetime.context_timestamp(user, fields.Datetime.now())
        return {
            'title': title,
            'company_name': self.company.name,
            'companies': self.companies.mapped('display_name'),
            'company_id': self.company.id,
            'period': self.period,
            'period_label': self.period_label,
            'date_from': fields.Date.to_string(self.date_from),
            'date_to': fields.Date.to_string(self.date_to),
            'prev_from': fields.Date.to_string(self.prev_from),
            'prev_to': fields.Date.to_string(self.prev_to),
            'currency_id': self.currency.id,
            'currency_name': self.currency.name,
            'mixed_currencies': self.mixed_currencies,
            'generated_by': user.name,
            'generated_at': fields.Datetime.to_string(now.replace(tzinfo=None)),
        }


def _clean_ids(value):
    if not value:
        return []
    if isinstance(value, int):
        value = [value]
    try:
        return [int(v) for v in value if v]
    except (TypeError, ValueError):
        return []


def _to_date(value):
    if not value:
        return None
    try:
        return fields.Date.to_date(value)
    except (TypeError, ValueError):
        return None
