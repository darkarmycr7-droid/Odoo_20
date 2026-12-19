import json

from odoo import http
from odoo.http import request
from odoo.http.stream import content_disposition


class AfkaryReportExport(http.Controller):

    @http.route('/afkary_reports/export', type='http', auth='user', methods=['POST'])
    def export(self, key, file_format='xlsx', filters='{}', order='', **kwargs):
        """ Download a report as XLSX or PDF. Rights are checked by the engine (as the current user). """
        try:
            parsed = json.loads(filters or '{}')
        except ValueError:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        content, name, mimetype = request.env['afkary.report.engine']._export(
            key, parsed, order or None, file_format)
        return request.make_response(content, headers=[
            ('Content-Type', mimetype), ('Content-Length', len(content)),
            ('Content-Disposition', content_disposition(name)),
        ])
