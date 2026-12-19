from odoo import api, fields, models

from ..services.registry import REPORTS


class AfkaryReportDefinition(models.Model):
    """ One catalog entry per report.

    The calculation lives in Python (services/, looked up by ``key``); this
    record holds what an administrator may change: title, order, and which
    reporting groups may open it.
    """
    _name = 'afkary.report.definition'
    _description = 'Report Definition'
    _order = 'category_id, sequence, id'

    key = fields.Char(required=True, help="Technical key of the report implementation.")
    name = fields.Char(required=True, translate=True)
    description = fields.Char(translate=True)
    category_id = fields.Many2one('afkary.report.category', required=True, ondelete='restrict', index=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    group_ids = fields.Many2many(
        'res.groups', 'afkary_report_definition_group_rel', 'definition_id', 'group_id',
        string='Authorised Groups',
        help="Users in any of these groups may open the report. "
             "Reporting administrators can always open every report.")
    implemented = fields.Boolean(compute='_compute_availability')
    is_available = fields.Boolean(
        compute='_compute_availability',
        help="The report is implemented and the Odoo applications it reads from are installed.")
    unavailable_reason = fields.Char(compute='_compute_availability')

    _key_uniq = models.Constraint('UNIQUE(key)', 'The report key must be unique.')

    @api.depends('key')
    def _compute_availability(self):
        for definition in self:
            report_cls = REPORTS.get(definition.key)
            definition.implemented = bool(report_cls)
            if not report_cls:
                definition.is_available = False
                definition.unavailable_reason = self.env._("Not implemented yet")
                continue
            missing = report_cls.missing_models(self.env)
            definition.is_available = not missing
            definition.unavailable_reason = (
                self.env._("Requires: %s", ", ".join(missing)) if missing else False
            )

    def _user_can_open(self, user=None):
        """ True if ``user`` (default: current) is authorised for every report in self. """
        user = user or self.env.user
        if user.has_group('afkary_advanced_reports.group_reporting_admin'):
            return True
        user_groups = user.all_group_ids
        return all(definition.group_ids & user_groups for definition in self)
