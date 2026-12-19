from odoo import fields, models


class AfkaryReportCategory(models.Model):
    _name = 'afkary.report.category'
    _description = 'Report Category'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, help="Technical key used by the report engine.")
    sequence = fields.Integer(default=10)
    icon = fields.Char(help="Material Symbols icon name available in Odoo, e.g. 'shopping_cart'.")
    description = fields.Char(translate=True)
    active = fields.Boolean(default=True)
    report_ids = fields.One2many('afkary.report.definition', 'category_id', string='Reports')

    _code_uniq = models.Constraint('UNIQUE(code)', 'The category code must be unique.')
