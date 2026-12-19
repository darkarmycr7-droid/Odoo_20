""" Report exports: Excel (XLSX) and PDF.

Both are built from the payload the screen shows (same report class, same
filters, same user), with every row instead of one page, so an export always
matches the report on screen. Nothing here reads data by itself.
"""
import io
import re
from datetime import datetime

import pytz

from odoo import fields
from odoo.tools.image import image_process
from odoo.tools.misc import format_date, format_datetime, formatLang

from .context import ID_FILTERS, ReportContext
from .period import tr

XLSX_ROW_LIMIT = 50000
PDF_ROW_LIMIT = 3000
NUMERIC = ('monetary', 'float', 'integer', 'percent')


def run_full(env, report_cls, filters, order=None, row_limit=XLSX_ROW_LIMIT, title=None):
    """ The report payload with up to ``row_limit`` rows (one page as large as allowed). """
    ctx = ReportContext(env, filters or {})
    payload = report_cls(ctx).run(offset=0, limit=row_limit, order=order)
    if title:
        payload['header']['title'] = title
    payload['filter_lines'] = describe_filters(env, report_cls, ctx)
    if payload.get('count', 0) > len(payload.get('rows') or []) and len(payload['rows']) >= row_limit:
        payload['notes'] = payload.get('notes', []) + [env._(
            "This export contains the first %(rows)s rows of %(count)s. Narrow the filters to export everything.",
            rows=row_limit, count=payload['count'])]
    return payload


def describe_filters(env, report_cls, ctx):
    """ [(label, value)] of the filters in effect, in words (for export headers and emails). """
    lines = []
    raw = ctx.raw
    for spec in report_cls.filter_descriptors(env):
        name, field = spec['name'], spec.get('field')
        if name == 'period':
            if 'period' in report_cls.filters and not report_cls.snapshot:
                lines.append((spec['label'], f"{ctx.period_label}: {ctx.fmt_date(ctx.date_from)} – {ctx.fmt_date(ctx.date_to)}"))
            continue
        if spec['type'] == 'selection':
            value = raw.get(field) or spec.get('default')
            if value:
                lines.append((spec['label'], dict(spec.get('options') or []).get(value, value)))
            continue
        if field in ID_FILTERS:
            ids = ctx.ids(field)
            if ids and spec['model'] in env:
                names = env[spec['model']].browse(ids).exists().mapped('display_name')
                if names:
                    lines.append((spec['label'], ", ".join(names)))
    return lines


def filename(payload, extension):
    title = re.sub(r'_+', '_', re.sub(r'[^\w\-]+', '_', payload['header']['title'])).strip('_') or 'report'
    stamp = payload['header']['generated_at'][:10]
    return f"{title}_{stamp}.{extension}"


# ----------------------------------------------------------------------
# Cell formatting (PDF, email body)
# ----------------------------------------------------------------------
class Formatter:
    def __init__(self, env, payload):
        self.env = env
        self.currencies = {}
        self.default_currency = env['res.currency'].browse(payload['header']['currency_id'])
        self.tz = env.context.get('tz') or env.user.tz or 'UTC'

    def currency(self, currency_id):
        if not currency_id:
            return self.default_currency
        if currency_id not in self.currencies:
            self.currencies[currency_id] = self.env['res.currency'].browse(currency_id)
        return self.currencies[currency_id]

    def __call__(self, value, kind, currency_id=None):
        if value is None or value is False or value == '':
            return ''
        env = self.env
        if kind == 'monetary':
            return formatLang(env, value, currency_obj=self.currency(currency_id))
        if kind == 'float':
            return formatLang(env, value, digits=2)
        if kind in ('integer', 'number'):
            return formatLang(env, value, digits=0)
        if kind == 'percent':
            return f"{formatLang(env, value, digits=1)} %"
        if kind == 'date':
            return format_date(env, value)
        if kind == 'datetime':
            return format_datetime(env, fields.Datetime.to_datetime(value), tz=self.tz, dt_format='short')
        return str(value)


def pdf_context(env, payload):
    """ Everything the PDF template needs, formatted. """
    fmt = Formatter(env, payload)
    columns = payload.get('columns') or []
    rows = []
    for row in payload.get('rows') or []:
        rows.append({
            'style': row.get('_style') or '', 'level': row.get('_level') or 0,
            'cells': [{'text': fmt(row.get(c['key']), c['type'], row.get('_currency_id')),
                       'numeric': c['type'] in NUMERIC,
                       'negative': c['type'] in NUMERIC and isinstance(row.get(c['key']), (int, float)) and row[c['key']] < 0}
                      for c in columns],
        })
    totals = payload.get('totals') or {}
    total_cells = None
    if columns and any(c.get('total') for c in columns) and totals:
        total_cells = [{'text': fmt(totals.get(c['key']), c['type']) if c.get('total') else '', 'numeric': c['type'] in NUMERIC}
                       for c in columns]
    kpis = [{'label': k['label'], 'value': fmt(k.get('value'), k.get('unit')),
             'previous': fmt(k.get('previous'), k.get('unit')) if k.get('comparable') and k.get('previous') is not None else '',
             'growth': fmt(k['growth'], 'percent') if k.get('comparable') and k.get('growth') is not None else '',
             'up': (k.get('growth') or 0) >= 0} for k in payload.get('kpis') or []]
    charts = []
    for chart in payload.get('charts') or []:
        values = [v or 0.0 for ds in chart['datasets'] for v in ds['data']]
        peak = max((abs(v) for v in values), default=0.0) or 1.0
        unit = 'integer' if chart.get('unit') == 'number' else chart.get('unit')
        lines = []
        for index, label in enumerate(chart['labels'][:15]):
            lines.append({'label': label, 'bars': [{
                'width': round(abs(ds['data'][index] or 0.0) / peak * 100, 1),
                'negative': (ds['data'][index] or 0.0) < 0, 'slot': ds.get('slot', i + 1),
                'text': fmt(ds['data'][index], unit)} for i, ds in enumerate(chart['datasets'])]})
        charts.append({'title': chart['title'], 'subtitle': chart.get('subtitle') or '', 'lines': lines,
                       'legend': [ds['label'] for ds in chart['datasets']] if len(chart['datasets']) > 1 else []})
    header = payload['header']
    generated = format_datetime(env, fields.Datetime.to_datetime(header['generated_at']), tz='UTC', dt_format='medium')
    return {
        'header': header, 'columns': columns, 'rows': rows, 'total_cells': total_cells, 'kpis': kpis, 'charts': charts,
        'kpi_rows': [kpis[i:i + 5] for i in range(0, len(kpis), 5)],
        'notes': payload.get('notes') or [], 'filter_lines': payload.get('filter_lines') or [],
        'generated': generated, 'company_id': header['company_id'],
        'count': payload.get('count', 0), 'shown': len(rows), 'landscape': len(columns) > 6,
        'period_text': header.get('snapshot_label') or f"{header['period_label']}: {fmt(header['date_from'], 'date')} – "
                                                       f"{fmt(header['date_to'], 'date')}",
    }


def build_pdf(env, payload):
    """ (content, extension). In tests Odoo renders HTML instead of calling wkhtmltopdf. """
    values = pdf_context(env, payload)
    ref = 'afkary_advanced_reports.action_report_pdf_landscape' if values['landscape'] else 'afkary_advanced_reports.action_report_pdf'
    content, kind = env['ir.actions.report']._render_qweb_pdf(ref, res_ids=None, data={'afk': values})
    return content, ('pdf' if kind == 'pdf' else 'html')


# ----------------------------------------------------------------------
# Excel
# ----------------------------------------------------------------------
def logo_png(company):
    """ The company logo as PNG bytes (Excel does not read SVG/WebP), or None. """
    if not company.logo:
        return None
    try:
        raw = bytes(company.logo)  # Odoo 20: binary fields hold raw bytes (BinaryValue)
        if raw[:8] == b'\x89PNG\r\n\x1a\n' or raw[:3] == b'\xff\xd8\xff':
            return raw
        return image_process(raw, size=(400, 160), output_format='PNG') or None
    except Exception:  # an unreadable logo must not prevent the export
        return None


def build_xlsx(env, payload):
    import xlsxwriter

    header = payload['header']
    output = io.BytesIO()
    book = xlsxwriter.Workbook(output, {'in_memory': True, 'remove_timezone': True,
                                        'default_date_format': 'yyyy-mm-dd'})
    sheet = book.add_worksheet((re.sub(r'[\[\]\*\?/\\:]', '', header['title']) or 'Report')[:31])
    base = {'font_name': 'Arial', 'font_size': 10, 'valign': 'vcenter'}

    def fmt(**extra):
        return book.add_format({**base, **extra})

    title_f = fmt(bold=True, font_size=16, font_color='#1F3A5F')
    eyebrow_f = fmt(bold=True, font_color='#2E6DA4')
    muted_f = fmt(font_color='#666666')
    label_f = fmt(bold=True)
    head_f = fmt(bold=True, bg_color='#E8EEF5', bottom=1, text_wrap=True)
    head_num_f = fmt(bold=True, bg_color='#E8EEF5', bottom=1, text_wrap=True, align='right')
    note_f = fmt(italic=True, font_color='#555555', text_wrap=True)

    currency_cache = {}

    def money_format(currency_id):
        currency = env['res.currency'].browse(currency_id or header['currency_id'])
        decimals = '0.' + '0' * currency.decimal_places if currency.decimal_places else '0'
        symbol = (currency.symbol or currency.name).replace('"', '')
        if currency.position == 'before':
            return f'"{symbol}" #,##{decimals};-"{symbol}" #,##{decimals}'
        return f'#,##{decimals} "{symbol}";-#,##{decimals} "{symbol}"'

    number_formats = {'float': '#,##0.00', 'integer': '#,##0', 'number': '#,##0', 'percent': '0.0" %"',
                      'date': 'yyyy-mm-dd', 'datetime': 'yyyy-mm-dd hh:mm'}

    def cell_format(kind, style='', level=0, currency_id=None):
        key = (kind, style, level, currency_id)
        if key not in currency_cache:
            props = dict(base)
            if kind == 'monetary':
                props['num_format'] = money_format(currency_id)
            elif kind in number_formats:
                props['num_format'] = number_formats[kind]
            if style in ('section', 'subtotal', 'total', 'grand'):
                props['bold'] = True
            if style == 'section':
                props['bg_color'] = '#F3F5F8'
            if style == 'total':
                props['top'] = 1
            if style == 'check':
                props['italic'] = True
                props['font_color'] = '#666666'
            if level and kind == 'char':
                props['indent'] = level
            currency_cache[key] = book.add_format(props)
        return currency_cache[key]

    tz = pytz.timezone(env.context.get('tz') or env.user.tz or 'UTC')

    def to_excel(value, kind):
        if value in (None, False, ''):
            return None
        if kind == 'date':
            return fields.Date.to_date(value)
        if kind == 'datetime':
            return pytz.utc.localize(fields.Datetime.to_datetime(value)).astimezone(tz).replace(tzinfo=None)
        return value

    def write(row, col, value, kind, cell_f):
        value = to_excel(value, kind)
        if value is None:
            sheet.write_blank(row, col, None, cell_f)
        elif isinstance(value, datetime) or kind == 'date':
            sheet.write_datetime(row, col, value, cell_f)
        elif kind in NUMERIC and isinstance(value, (int, float)):
            sheet.write_number(row, col, value, cell_f)
        else:
            sheet.write_string(row, col, str(value), cell_f)

    # -- header --------------------------------------------------------
    company = env['res.company'].browse(header['company_id'])
    text_col = 0
    logo = logo_png(company)
    if logo:
        sheet.insert_image(0, 0, 'logo.png', {'image_data': io.BytesIO(logo), 'x_scale': 0.5, 'y_scale': 0.5,
                                              'object_position': 3, 'x_offset': 2, 'y_offset': 2})
        text_col = 2
    sheet.set_row(0, 30)
    sheet.write(0, text_col, header['title'], title_f)
    sheet.write(1, text_col, ", ".join(header.get('companies') or [header['company_name']]), eyebrow_f)
    period = header.get('snapshot_label') or (f"{header['period_label']}: {header['date_from']} – {header['date_to']}"
                                              + (f"  ({env._('compared with')} {header['prev_from']} – {header['prev_to']})"
                                                 if payload.get('kpis') else ''))
    sheet.write(2, text_col, period, muted_f)
    generated = format_datetime(env, fields.Datetime.to_datetime(header['generated_at']), tz='UTC', dt_format='medium')
    sheet.write(3, text_col, env._("Generated %(when)s by %(user)s · Currency: %(currency)s", when=generated,
                                   user=header['generated_by'], currency=header['currency_name']), muted_f)
    row = 5
    for label, value in payload.get('filter_lines') or []:
        sheet.write(row, 0, label, label_f)
        sheet.write(row, 1, value)
        row += 1
    if payload.get('filter_lines'):
        row += 1

    # -- KPIs ------------------------------------------------------------
    kpis = payload.get('kpis') or []
    if kpis:
        for col, text in enumerate((env._("Indicator"), env._("Value"), env._("Previous Period"), env._("Change %"))):
            sheet.write(row, col, text, head_f if col == 0 else head_num_f)
        row += 1
        for kpi in kpis:
            unit = 'integer' if kpi.get('unit') == 'number' else kpi.get('unit')
            sheet.write(row, 0, kpi['label'], label_f)
            write(row, 1, kpi.get('value'), unit, cell_format(unit))
            if kpi.get('comparable'):
                write(row, 2, kpi.get('previous'), unit, cell_format(unit))
                write(row, 3, kpi.get('growth'), 'percent', cell_format('percent'))
            row += 1
        row += 1

    # -- notes -------------------------------------------------------------
    columns = payload.get('columns') or []
    width = max(len(columns), 4)
    for note in payload.get('notes') or []:
        sheet.merge_range(row, 0, row, width - 1, note, note_f)
        sheet.set_row(row, 15 * (1 + len(note) // 140))
        row += 1
    if payload.get('notes'):
        row += 1

    # -- table -------------------------------------------------------------
    if columns:
        table_top = row
        for col, column in enumerate(columns):
            sheet.write(row, col, column['label'], head_num_f if column['type'] in NUMERIC else head_f)
        sheet.set_row(row, 30)
        widths = [max(10, min(len(str(c['label'])) + 2, 40)) for c in columns]
        row += 1
        for data in payload.get('rows') or []:
            style, level = data.get('_style') or '', data.get('_level') or 0
            for col, column in enumerate(columns):
                value = data.get(column['key'])
                write(row, col, value, column['type'],
                      cell_format(column['type'], style, level if col == 0 else 0, data.get('_currency_id')))
                if column['type'] == 'char' and value:
                    widths[col] = max(widths[col], min(len(str(value)) + 2 + 2 * level, 60))
                elif column['type'] in NUMERIC:
                    widths[col] = max(widths[col], 14)
            row += 1
        totals = payload.get('totals') or {}
        if any(c.get('total') for c in columns) and totals:
            total_f = book.add_format({**base, 'bold': True, 'top': 1})
            sheet.write(row, 0, env._("Total"), total_f)
            for col, column in enumerate(columns):
                if col and column.get('total'):
                    write(row, col, totals.get(column['key']), column['type'], cell_format(column['type'], 'total'))
            row += 1
        for col, size in enumerate(widths):
            sheet.set_column(col, col, size)
        sheet.freeze_panes(table_top + 1, 0)
        if payload.get('rows'):
            sheet.autofilter(table_top, 0, table_top + len(payload['rows']), len(columns) - 1)
    else:
        sheet.set_column(0, 0, 32)
        sheet.set_column(1, 3, 18)

    # -- charts (native Excel charts on their own sheet) --------------------
    charts = payload.get('charts') or []
    if charts:
        chart_sheet = book.add_worksheet(env._("Charts")[:31])
        chart_sheet.set_column(0, 0, 34)
        chart_sheet.set_column(1, 6, 16)
        top = 0
        for chart in charts:
            unit = 'integer' if chart.get('unit') == 'number' else chart.get('unit')
            chart_sheet.write(top, 0, chart['title'], label_f)
            chart_sheet.write(top + 1, 0, '', head_f)
            for i, dataset in enumerate(chart['datasets']):
                chart_sheet.write(top + 1, i + 1, dataset['label'], head_num_f)
            for r, label in enumerate(chart['labels']):
                chart_sheet.write_string(top + 2 + r, 0, str(label))
                for i, dataset in enumerate(chart['datasets']):
                    value = dataset['data'][r]
                    if isinstance(value, (int, float)):
                        chart_sheet.write_number(top + 2 + r, i + 1, value, cell_format(unit))
            n = len(chart['labels'])
            if n:
                kind = {'hbar': 'bar', 'bar': 'column', 'line': 'line'}.get(chart.get('type'), 'column')
                excel_chart = book.add_chart({'type': kind})
                palette = ('#2E6DA4', '#E39B3B', '#5A9E6F', '#8E6BB8')
                sheet_name = chart_sheet.get_name().replace("'", "''")
                for i, dataset in enumerate(chart['datasets']):
                    color = palette[i % len(palette)]
                    excel_chart.add_series({
                        'name': dataset['label'],
                        'categories': f"='{sheet_name}'!$A${top + 3}:$A${top + 2 + n}",
                        'values': f"='{sheet_name}'!${chr(66 + i)}${top + 3}:${chr(66 + i)}${top + 2 + n}",
                        'fill': {'color': color}, 'line': {'color': color, 'width': 2},
                    })
                excel_chart.set_title({'name': chart['title'], 'name_font': {'size': 11}})
                excel_chart.set_legend({'none': len(chart['datasets']) < 2, 'position': 'bottom'})
                if kind == 'bar':
                    excel_chart.set_y_axis({'reverse': True})
                excel_chart.set_size({'width': 640, 'height': max(300, 22 * n + 80) if kind == 'bar' else 320})
                chart_sheet.insert_chart(top, len(chart['datasets']) + 2, excel_chart)
            top += max(n + 4, 18 if n else 4)
    book.close()
    return output.getvalue()


def export(env, report_cls, filters, fmt, order=None, title=None):
    """ (content bytes, filename, mimetype) of a report export in ``fmt`` ('xlsx' or 'pdf'). """
    if fmt == 'xlsx':
        payload = run_full(env, report_cls, filters, order, XLSX_ROW_LIMIT, title)
        return (build_xlsx(env, payload), filename(payload, 'xlsx'),
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    payload = run_full(env, report_cls, filters, order, PDF_ROW_LIMIT, title)
    content, extension = build_pdf(env, payload)
    if isinstance(content, str):
        content = content.encode()
    return content, filename(payload, extension), 'application/pdf' if extension == 'pdf' else 'text/html'


def summary_html(env, payload, intro):
    """ Short HTML body for scheduled emails: intro, period, KPIs. """
    from markupsafe import Markup, escape
    fmt = Formatter(env, payload)
    header = payload['header']
    period = header.get('snapshot_label') or f"{header['period_label']}: {fmt(header['date_from'], 'date')} – {fmt(header['date_to'], 'date')}"
    rows = Markup('').join(
        Markup('<tr><td style="padding:4px 12px 4px 0;color:#555">%s</td><td style="padding:4px 0;text-align:right"><b>%s</b></td></tr>')
        % (k['label'], fmt(k.get('value'), 'integer' if k.get('unit') == 'number' else k.get('unit')))
        for k in payload.get('kpis') or [])
    filters = Markup('').join(Markup('<div style="color:#555">%s: %s</div>') % (label, value)
                              for label, value in payload.get('filter_lines') or [])
    return Markup(
        '<div style="font-family:Arial,sans-serif;font-size:13px">'
        '<p>%s</p><h3 style="margin:8px 0 2px">%s</h3><div style="color:#555;margin-bottom:6px">%s · %s</div>%s'
        '%s<p style="color:#888;font-size:11px;margin-top:12px">%s</p></div>'
    ) % (intro, header['title'], escape(", ".join(header.get('companies') or [])), period, filters,
         Markup('<table style="margin-top:8px;border-collapse:collapse">%s</table>') % rows if rows else '',
         env._("Figures computed with your own Odoo access rights. The full report is attached."))
