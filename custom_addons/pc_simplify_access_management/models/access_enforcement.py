# -*- coding: utf-8 -*-
# Copyright © 2024 Pro Comrades (http://www.procomrades.com)
# @author: Pro Comrades (info@procomrades.com)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl-3.0.html).
"""
Backend enforcement of the "Domain Access" and "Read-Only" rules.

Odoo 20 migration note
----------------------
On Odoo 19 these rules were implemented by overriding ``ir.model.access.check``
(models/ir_model_access.py) and ``ir.rule._compute_domain`` (models/ir_rule.py).
Odoo 20 removed both models: model permissions and record rules were merged
into ``ir.access`` and every check now goes through ``BaseModel._access_domain``.
That single method is used for model access, record access, searches, reads,
create/write/unlink, exports and RPC calls, so overriding it enforces the rules
everywhere, the same way Odoo's own rules are enforced.

Behaviour (agreed for the Odoo 20 version):

* Rules can only *restrict*: the result is always ``standard Odoo access AND
  access management restriction``. Access Management can never grant more than
  the user's groups, ACLs and record rules allow.
* Read-Only: a user in an active read-only rule cannot create, write or delete.
* Domain Access: when a user has lines for a model, the operation is allowed only
  if one of the lines grants that right, and only on records matching that
  line's filter (when "Apply Filter" is set). Lines are combined with OR.
* For res.partner, the partners of users always stay readable/writable, as on
  Odoo 19 (users must be able to see each other).
* A rule applies when it is active, lists the user, and either "Apply Without
  Company" is set or the current company is one of its companies.
* Superuser / sudo() is never restricted (standard Odoo behaviour).
"""
import logging

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError
from odoo.fields import Domain
from odoo.tools import SQL
from odoo.tools.safe_eval import safe_eval, datetime as safe_datetime

from .domain_prepare import compute_domain, prepare_domain_v2

_logger = logging.getLogger(__name__)

UNINSTALL_PARAM = 'uninstall_simplify_access_management'

RIGHT_COLUMN = {
    'read': 'read_right',
    'create': 'create_right',
    'write': 'write_right',
    'unlink': 'delete_right',
}

# Models of this module: never restricted by its own rules, so an Access
# Management manager can always repair a configuration.
OWN_MODELS = frozenset({
    'access.management', 'access.domain.ah', 'action.data', 'view.data', 'menu.item',
    'hide.field', 'hide.view.nodes', 'store.model.nodes', 'remove.action',
    'hide.filters.groups', 'store.filters.groups', 'hide.chatter',
})


class BaseAccessManagementEnforcement(models.AbstractModel):
    _inherit = 'base'

    # ------------------------------------------------------------------
    # Rule lookup (raw SQL on purpose: these methods run inside the access
    # check itself and must not trigger access checks recursively)
    # ------------------------------------------------------------------

    @api.model
    def _pc_am_enabled(self):
        if self.env.su or self._name in OWN_MODELS or self._abstract:
            return False
        # the registry is not ready while modules are being installed/upgraded:
        # the tables of this module may not exist yet.
        if not self.env.registry.ready or 'access.domain.ah' not in self.env.registry:
            return False
        if self.env['ir.config_parameter'].sudo().get_str(UNINSTALL_PARAM):
            return False
        return True

    @api.model
    def _pc_am_company_condition(self):
        return SQL(
            """(am.is_apply_on_without_company OR EXISTS (
                    SELECT 1 FROM access_management_comapnay_rel AS rel_com
                     WHERE rel_com.access_management_id = am.id
                       AND rel_com.company_id = %s))""",
            self.env.company.id,
        )

    @api.model
    def _pc_am_readonly_rule(self):
        """Name of an active read-only rule applying to the current user, or None."""
        self.env.cr.execute(SQL(
            """SELECT am.name
                 FROM access_management AS am
                 JOIN access_management_users_rel_ah AS rel ON rel.access_management_id = am.id
                WHERE rel.user_id = %s AND am.active AND am.readonly AND %s
                ORDER BY am.id LIMIT 1""",
            self.env.uid, self._pc_am_company_condition(),
        ))
        row = self.env.cr.fetchone()
        return row and (row[0] or '') if row else None

    @api.model
    def _pc_am_domain_lines(self):
        """Domain Access lines of the current user for this model (dicts)."""
        self.env.cr.execute(SQL(
            """SELECT dm.apply_domain, dm.domain, dm.read_right, dm.create_right,
                      dm.write_right, dm.delete_right, am.name AS rule
                 FROM access_domain_ah AS dm
                 JOIN access_management AS am ON am.id = dm.access_management_id
                 JOIN access_management_users_rel_ah AS rel ON rel.access_management_id = am.id
                 JOIN ir_model AS im ON im.id = dm.model_id
                WHERE rel.user_id = %s AND am.active AND im.model = %s AND %s
                ORDER BY dm.id""",
            self.env.uid, self._name, self._pc_am_company_condition(),
        ))
        return self.env.cr.dictfetchall()

    @api.model
    def _pc_am_eval_domain(self, domain_str):
        """Evaluate a saved filter exactly like Odoo 19 did (plus Odoo's standard
        access evaluation context, so domains built by the Odoo 20 editor work)."""
        eval_context = dict(self.env['ir.access']._eval_context())
        eval_context.update({
            'datetime': safe_datetime,
            'relativedelta': relativedelta,
            'context_today': lambda: fields.Date.context_today(self),
            'uid': self.env.uid,
        })
        dom = safe_eval((domain_str or '[]').replace('.to_utc()', ''), eval_context)
        domain_list = []
        for item in dom or []:
            if isinstance(item, (list, tuple)) and len(item) == 3:
                leaf = compute_domain(self.env, item, self._name)
                if leaf[1] == 'date_filter':
                    domain_list += prepare_domain_v2(self.env, leaf)
                else:
                    domain_list.append(leaf)
            else:
                domain_list.append(item)
        return Domain(domain_list) if domain_list else Domain.TRUE

    @api.model
    def _pc_am_user_partner_domain(self):
        self.env.cr.execute(SQL("SELECT partner_id FROM res_users"))
        return Domain('id', 'in', [row[0] for row in self.env.cr.fetchall()])

    @api.model
    def _pc_am_cache_day(self):
        # part of the cache key: filters such as "today" or "this month" are
        # evaluated again every day.
        return fields.Date.context_today(self.with_user(self.env.uid))

    @api.model
    @api.ormcache('operation', 'self.env._access_context', 'self._pc_am_cache_day()')
    def _pc_am_restriction(self, operation):
        """Restriction added by Access Management for ``operation``.

        :return: ``(domain, rule_name)``; ``domain`` is None when no rule applies.
        """
        if not self._pc_am_enabled():
            return None, None
        if operation != 'read':
            readonly_rule = self._pc_am_readonly_rule()
            if readonly_rule is not None:
                return Domain.FALSE, readonly_rule
        lines = self._pc_am_domain_lines()
        if not lines:
            return None, None
        allowed = [line for line in lines if line[RIGHT_COLUMN[operation]]]
        if not allowed:
            if operation == 'read':
                # Same result as on Odoo 19 (unchecking "Read" sets the filter
                # [('id', '=', False)]): the user sees no record of the model,
                # lists open empty instead of raising an error.
                return Domain('id', '=', False), lines[0]['rule']
            return Domain.FALSE, lines[0]['rule']
        domains = []
        for line in allowed:
            if operation == 'create' or not (line['apply_domain'] and line['domain']):
                domains.append(Domain.TRUE)
                continue
            try:
                domains.append(self._pc_am_eval_domain(line['domain']))
            except Exception:  # noqa: BLE001 - an invalid saved filter must fail closed
                _logger.exception("Access Management rule %r: invalid filter %r on %s",
                                  line['rule'], line['domain'], self._name)
                domains.append(Domain.FALSE)
        restriction = Domain.OR(domains)
        if self._name == 'res.partner' and not restriction.is_true():
            restriction |= self._pc_am_user_partner_domain()
        return restriction, allowed[0]['rule']

    # ------------------------------------------------------------------
    # Enforcement
    # ------------------------------------------------------------------

    @api.model
    def _access_domain(self, operation):
        domain = super()._access_domain(operation)
        restriction, _rule = self._pc_am_restriction(operation)
        if restriction is None:
            return domain
        return domain & restriction

    def _pc_am_access_error(self, operation):
        """Return the Odoo 19 "Due to access management rule" error when an
        Access Management rule (and not standard Odoo access) is the reason why
        ``operation`` is refused on ``self``; otherwise None."""
        if self.env.su:
            return None
        restriction, rule = self._pc_am_restriction(operation)
        if restriction is None or restriction.is_true():
            return None
        if restriction.is_false():
            return (self[:1] or self)._pc_am_error(operation, rule)
        records = self._origin.sudo().with_context(active_test=False)
        allowed_by_odoo = records.filtered_domain(super()._access_domain(operation))
        failing = allowed_by_odoo - allowed_by_odoo.filtered_domain(restriction)
        if failing:
            return failing[:1].with_env(self.env)._pc_am_error(operation, rule)
        return None

    def _pc_am_check(self, operation):
        """Raise the Odoo 19 error before the standard check."""
        error = self._pc_am_access_error(operation)
        if error:
            raise error

    def _make_access_error_message(self, operation, domain):
        # Odoo 20 builds every access error here (ORM, RPC, UI): keep the
        # explicit Access Management message when one of its rules is the cause.
        return self._pc_am_access_error(operation) or super()._make_access_error_message(operation, domain)

    def _pc_am_error(self, mode=None, rule=None):
        # the user may not be allowed to read the record: compute its name as sudo
        record = self.sudo()
        msg_heads = {
            'unlink': _("Due to access management rule,\nYou are not allowed to delete record '%(record)s' from (%(document_model)s) model.",
                        record=record.display_name, document_model=self._name),
            'write': _("Due to access management rule,\nYou are not allowed to edit record '%(record)s' from (%(document_model)s) model.",
                       record=record.display_name, document_model=self._name),
            'create': _("Due to access management rule,\nYou are not allowed to create records from (%(document_model)s) model.",
                        document_model=self._name),
            'read': _("Due to access management rule,\nYou are not allowed to read records from (%(document_model)s) model.",
                      document_model=self._name),
        }
        resolution_info = _("Check Applied Rule on Access Management:\n %(access_name)s", access_name=rule or '')
        return AccessError("%s\n\n%s" % (msg_heads.get(mode, msg_heads['write']), resolution_info))

    def _display_access_management_error(self, mode=None, rule=None):
        raise self._pc_am_error(mode, rule)

    @api.model_create_multi
    def create(self, vals_list):
        self.browse()._pc_am_check('create')
        return super().create(vals_list)

    def write(self, vals):
        if self:
            self._pc_am_check('write')
        return super().write(vals)

    def unlink(self):
        if self:
            self._pc_am_check('unlink')
        return super().unlink()
