""" Date period presets shared by every report.

"This ..." periods run up to today (period-to-date) and are compared with the
same span one unit earlier (e.g. 1-13 Dec vs 1-13 Nov), so growth percentages
compare like with like. "Last ..." periods are complete calendar periods and
are compared with the complete period before them.
"""
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo.tools.translate import LazyTranslate

_lt = LazyTranslate(__name__)

PERIODS = [
    ('today', _lt("Today")),
    ('yesterday', _lt("Yesterday")),
    ('this_week', _lt("This Week")),
    ('last_week', _lt("Last Week")),
    ('this_month', _lt("This Month")),
    ('last_month', _lt("Last Month")),
    ('this_quarter', _lt("This Quarter")),
    ('this_year', _lt("This Year")),
    ('last_year', _lt("Last Year")),
    ('this_fiscal_year', _lt("This Fiscal Year")),
    ('last_fiscal_year', _lt("Last Fiscal Year")),
    ('custom', _lt("Custom Range")),
]
PERIOD_KEYS = {key for key, _label in PERIODS}


def tr(env, value):
    """ Translate a lazy label in the language of ``env`` (works outside requests too). """
    if hasattr(value, '_translate'):
        return value._translate(env.lang or 'en_US')
    return str(value) if value is not None else ''


def _week_start(day: date, week_start: int) -> date:
    """ week_start: 1 = Monday ... 7 = Sunday (res.lang convention). """
    offset = (day.isoweekday() - week_start) % 7
    return day - timedelta(days=offset)


def resolve_period(key, today, date_from=None, date_to=None, week_start=1):
    """ Return (date_from, date_to, prev_from, prev_to) as ``date`` objects. """
    if key not in PERIOD_KEYS:
        key = 'this_month'
    day = timedelta(days=1)

    if key == 'today':
        return today, today, today - day, today - day
    if key == 'yesterday':
        y = today - day
        return y, y, y - day, y - day
    if key == 'this_week':
        start = _week_start(today, week_start)
        return start, today, start - timedelta(days=7), today - timedelta(days=7)
    if key == 'last_week':
        start = _week_start(today, week_start) - timedelta(days=7)
        end = start + timedelta(days=6)
        return start, end, start - timedelta(days=7), end - timedelta(days=7)
    if key == 'this_month':
        start = today.replace(day=1)
        return start, today, start - relativedelta(months=1), today - relativedelta(months=1)
    if key == 'last_month':
        start = today.replace(day=1) - relativedelta(months=1)
        end = today.replace(day=1) - day
        prev_start = start - relativedelta(months=1)
        return start, end, prev_start, start - day
    if key == 'this_quarter':
        start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
        return start, today, start - relativedelta(months=3), today - relativedelta(months=3)
    if key == 'this_year':
        start = date(today.year, 1, 1)
        return start, today, start - relativedelta(years=1), today - relativedelta(years=1)
    if key == 'last_year':
        start, end = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
        return start, end, date(today.year - 2, 1, 1), date(today.year - 2, 12, 31)

    # custom: same number of days immediately before
    date_from = date_from or today.replace(day=1)
    date_to = date_to or today
    if date_to < date_from:
        date_from, date_to = date_to, date_from
    length = (date_to - date_from).days + 1
    return date_from, date_to, date_from - timedelta(days=length), date_from - day
