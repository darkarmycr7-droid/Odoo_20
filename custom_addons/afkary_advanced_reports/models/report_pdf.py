from odoo import api, models


class AfkaryReportDocument(models.AbstractModel):
    """ Values of the PDF export template: prepared by services/export.py. """
    _name = 'report.afkary_advanced_reports.report_document'
    _description = 'Reporting: PDF export'

    @api.model
    def _get_report_values(self, docids, data=None):
        values = dict((data or {}).get('afk') or {})
        company = self.env['res.company'].browse(values.get('company_id')) if values.get('company_id') else self.env.company
        return {'afk': values, 'company': company, 'doc_ids': [], 'docs': self.env['afkary.report.definition']}
