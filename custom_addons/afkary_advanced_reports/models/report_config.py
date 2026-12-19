from odoo import api, fields, models
from odoo.exceptions import ValidationError


class AfkaryReportConfig(models.Model):
    """ A saved report configuration: one report with its filters and sort order.

    Filters are stored as entered (e.g. period "this_month"), so a saved
    configuration stays relative: "This Month" is always the current month.
    Saving a configuration never grants access: it opens only for users who
    may open its report, and figures are always computed with the viewer's own
    Odoo rights.
    """
    _name = 'afkary.report.config'
    _description = 'Saved Report Configuration'
    _order = 'report_key, sequence, name, id'

    name = fields.Char(required=True, translate=False)
    sequence = fields.Integer(default=10)
    report_key = fields.Char(required=True, index=True)
    definition_id = fields.Many2one('afkary.report.definition', string='Report', compute='_compute_definition',
                                    store=True, ondelete='cascade', index=True)
    filters = fields.Json(default=dict)
    order = fields.Char(string='Sort Order')
    user_id = fields.Many2one('res.users', string='Owner', required=True, default=lambda self: self.env.user,
                              index=True, ondelete='cascade')
    shared = fields.Boolean(help="Visible to every user who may open this report (figures are still computed with "
                                 "each user's own access rights).")
    is_default = fields.Boolean(string='Open by Default',
                                help="Applied automatically when the owner opens the report.")
    filters_summary = fields.Text(compute='_compute_filters_summary')

    @api.depends('report_key')
    def _compute_definition(self):
        definitions = {d.key: d for d in self.env['afkary.report.definition'].sudo().search(
            [('key', 'in', self.mapped('report_key'))])}
        for config in self:
            config.definition_id = definitions.get(config.report_key)

    @api.depends('report_key', 'filters')
    def _compute_filters_summary(self):
        for config in self:
            config.filters_summary = self.env['afkary.report.engine']._describe(config.report_key, config.filters)

    @api.constrains('filters')
    def _check_filters(self):
        for config in self:
            if config.filters and not isinstance(config.filters, dict):
                raise ValidationError(self.env._("Report filters must be a dictionary."))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._unset_other_defaults()
        return records

    def write(self, vals):
        result = super().write(vals)
        if vals.get('is_default'):
            self._unset_other_defaults()
        return result

    def _unset_other_defaults(self):
        for config in self.filtered('is_default'):
            self.search([('user_id', '=', config.user_id.id), ('report_key', '=', config.report_key),
                         ('is_default', '=', True), ('id', '!=', config.id)]).write({'is_default': False})

    def action_open(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.client',
            'tag': 'afkary_reports.dashboard' if self.report_key == 'dashboard' else 'afkary_reports.report',
            'name': self.definition_id.name or self.name,
            'params': {'key': self.report_key, 'config_id': self.id},
        }
