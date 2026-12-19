# -*- coding: utf-8 -*-
# Copyright © 2024 Pro Comrades (http://www.procomrades.com)
# @author: Pro Comrades (info@procomrades.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html).
"""
Domain helpers used by the Domain Access rules.

Odoo 20 migration note: these two helpers come from the Odoo 19 module
``pc_advanced_web_domain_widget`` (models/domain_prepare.py), which cannot be
installed on Odoo 20. They are bundled here so that rules saved on Odoo 19
keep the same meaning:

* ``compute_domain``: the value ``0`` on a field pointing to res.users /
  res.company means "current user" / "current companies";
* ``prepare_domain_v2``: the virtual ``date_filter`` operator ("today",
  "this_month", "last_7_days", ...).

The only change is that they receive the environment explicitly instead of
reading ``odoo.http.request``, so they also work for RPC, cron and shell calls.
"""
from datetime import datetime, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import fields


def compute_domain(env, domain_tuple, model):
    """Replace the ``0`` placeholder by the current user / companies.

    :param env: environment of the user the domain is evaluated for
    :param domain_tuple: a (field_path, operator, value) leaf
    :param model: name of the model the leaf applies to
    :return: the (possibly modified) leaf as a tuple
    """
    left_value, operator_value, right_value = domain_tuple[0], domain_tuple[1], domain_tuple[2]
    if not isinstance(left_value, str):
        return tuple(domain_tuple)
    left_user = False
    left_company = False
    model_name = model
    for field_name in left_value.split('.'):
        left_user = False
        left_company = False
        model_obj = env.get(model_name) if model_name else None
        field = model_obj._fields.get(field_name) if model_obj is not None else None
        if field is not None and field.type in ('many2one', 'many2many', 'one2many'):
            model_name = field.comodel_name
            if model_name == 'res.users':
                left_user = True
            if model_name == 'res.company':
                left_company = True
        else:
            model_name = False

    if left_user and operator_value in ('in', 'not in'):
        if isinstance(right_value, (list, tuple)) and 0 in right_value:
            right_value = list(right_value)
            right_value[right_value.index(0)] = env.user.id

    if left_company:
        if operator_value in ('in', 'not in'):
            if isinstance(right_value, (list, tuple)) and 0 in right_value:
                right_value = list(right_value)
                right_value.pop(right_value.index(0))
                right_value.extend(env.companies.ids)
        elif operator_value == '=' and right_value == 0:
            right_value = env.company.id

    return (left_value, operator_value, right_value)


def prepare_domain_v2(env, domain):
    """Expand a ``(field, 'date_filter', period)`` leaf into real conditions."""
    if not isinstance(domain, (tuple, list)):
        return [domain]
    field_name, operator, val = domain[0], domain[1], domain[2]
    if operator != "date_filter":
        return [tuple(domain)]

    tz = pytz.timezone(env.user.tz or 'UTC')
    current_date = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    to_str = fields.Datetime.to_string

    def between(start, end):
        return ["&", (field_name, ">=", to_str(start)), (field_name, "<", to_str(end))]

    if val == "today":
        return between(current_date, current_date + timedelta(days=1))
    if val == "this_week":
        start = current_date - timedelta(days=current_date.weekday())
        return between(start, start + timedelta(days=7))
    if val == "this_month":
        start = current_date.replace(day=1)
        return between(start, start + relativedelta(months=1))
    if val == "this_quarter":
        start = current_date.replace(month=((current_date.month - 1) // 3) * 3 + 1, day=1)
        return between(start, start + relativedelta(months=3))
    if val == "this_year":
        start = current_date.replace(month=1, day=1)
        return between(start, start + relativedelta(years=1))
    if val == "last_day":
        return between(current_date - timedelta(days=1), current_date)
    if val == "last_week":
        end = current_date - timedelta(days=current_date.weekday())
        return between(end - timedelta(days=7), end)
    if val == "last_month":
        end = current_date.replace(day=1)
        return between(end - relativedelta(months=1), end)
    if val == "last_quarter":
        end = current_date.replace(month=((current_date.month - 1) // 3) * 3 + 1, day=1)
        return between(end - relativedelta(months=3), end)
    if val == "last_year":
        return between(current_date.replace(year=current_date.year - 1, month=1, day=1),
                       current_date.replace(month=1, day=1))
    if val == "last_7_days":
        return [(field_name, ">=", to_str(current_date - timedelta(days=6)))]
    if val == "last_30_days":
        return [(field_name, ">=", to_str(current_date - timedelta(days=29)))]
    if val == "last_90_days":
        return [(field_name, ">=", to_str(current_date - timedelta(days=89)))]
    if val == "last_365_days":
        return [(field_name, ">=", to_str(current_date - timedelta(days=364)))]
    if val == "next_day":
        start = current_date + timedelta(days=1)
        return between(start, start + timedelta(days=1))
    if val == "next_week":
        start = current_date + timedelta(days=(7 - current_date.weekday()))
        return between(start, start + timedelta(days=7))
    if val == "next_month":
        start = current_date.replace(day=1) + relativedelta(months=1)
        return between(start, start + relativedelta(months=1))
    if val == "next_quarter":
        start = current_date.replace(month=((current_date.month - 1) // 3) * 3 + 1, day=1) + relativedelta(months=3)
        return between(start, start + relativedelta(months=3))
    if val == "next_year":
        start = current_date.replace(year=current_date.year + 1, month=1, day=1)
        return between(start, start + relativedelta(years=1))
    return [tuple(domain)]
