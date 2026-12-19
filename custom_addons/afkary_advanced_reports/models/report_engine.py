import logging

from odoo import api, models
from odoo.tools import SQL
from odoo.tools.sql import create_index, table_exists
from odoo.exceptions import AccessError, UserError

from ..services import export
from ..services.context import ReportContext
from ..services.period import PERIODS, tr
from ..services.registry import REPORTS

_logger = logging.getLogger(__name__)

GROUP_USER = 'afkary_advanced_reports.group_reporting_user'
GROUP_EXPORT = 'afkary_advanced_reports.group_reporting_export'
GROUP_ADMIN = 'afkary_advanced_reports.group_reporting_admin'


class AfkaryReportEngine(models.AbstractModel):
    """ RPC entry point of the reporting app.

    Nothing here runs with elevated rights: each report reads through the
    caller's environment, so Odoo access rights, record rules and the
    companies active in the company switcher are always enforced. On top of
    that, a report only runs for users authorised on its definition.
    """
    _name = 'afkary.report.engine'
    _description = 'Reporting Engine'

    # Indexes this module needs on other applications' tables. Odoo already indexes every other column
    # the reports filter on. This module does not depend on those applications, so they may be installed
    # after it (or in the same run, loaded after it): the indexes are checked once the registry is loaded,
    # which costs one lookup and builds a missing index only once.
    _EXTRA_INDEXES = [
        # POS payment reports filter payments by date range; the table grows with every sale
        ('afkary_pos_payment_payment_date_idx', 'pos_payment', ['payment_date']),
    ]

    def _register_hook(self):
        super()._register_hook()
        self._ensure_extra_indexes()

    def _ensure_extra_indexes(self):
        cr = self.env.cr
        try:
            with cr.savepoint():
                cr.execute(SQL("SELECT indexname FROM pg_indexes WHERE indexname IN %s",
                               tuple(name for name, _table, _columns in self._EXTRA_INDEXES)))
                existing = {name for name, in cr.fetchall()}
                for name, table, columns in self._EXTRA_INDEXES:
                    if name not in existing and table_exists(cr, table):
                        create_index(cr, name, table, columns)
                        _logger.info("Created index %s", name)
        except Exception:  # never prevent the server from starting (e.g. a read-only replica)
            _logger.warning("Could not check the reporting indexes", exc_info=True)

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------
    def _check_reporting_user(self):
        if not self.env.user.has_group(GROUP_USER):
            raise AccessError(self.env._("You are not allowed to use Reporting & Analytics."))

    def _get_definition(self, key):
        """ The definition of ``key`` if the current user may open it. """
        self._check_reporting_user()
        definition = self.env['afkary.report.definition'].search([('key', '=', key)], limit=1)
        if not definition or not definition._user_can_open():
            raise AccessError(self.env._("You are not allowed to open this report."))
        if not definition.is_available:
            raise AccessError(self.env._(
                "This report is not available: %s", definition.unavailable_reason or ""))
        return definition

    def _report_class(self, key):
        if key == 'dashboard':
            self._check_reporting_user()
            return REPORTS['dashboard'], None
        definition = self._get_definition(key)
        return REPORTS[key], definition

    # ------------------------------------------------------------------
    # Public API (called from the web client)
    # ------------------------------------------------------------------
    @api.model
    @api.readonly
    def get_catalog(self):
        """ Categories and the reports the user may open, in display order. """
        self._check_reporting_user()
        definitions = self.env['afkary.report.definition'].search([])
        categories = {}
        for definition in definitions:
            if not definition._user_can_open():
                continue
            category = definition.category_id
            entry = categories.setdefault(category.id, {
                'id': category.id, 'code': category.code, 'name': category.name,
                'icon': category.icon, 'description': category.description,
                'sequence': category.sequence, 'reports': [],
            })
            entry['reports'].append({
                'key': definition.key, 'name': definition.name,
                'description': definition.description or '',
                'available': definition.is_available,
                'reason': definition.unavailable_reason or '',
            })
        result = sorted(categories.values(), key=lambda c: (c['sequence'], c['id']))
        return {
            'categories': [c for c in result if c['reports']],
            'can_export': self.env.user.has_group(GROUP_EXPORT),
            'is_admin': self.env.user.has_group(GROUP_ADMIN),
        }

    @api.model
    @api.readonly
    def get_report_meta(self, key, config_id=None):
        report_cls, definition = self._report_class(key)
        configs = self._configs(key)
        config = (configs.filtered(lambda c: c.id == config_id) if config_id else
                  configs.filtered(lambda c: c.is_default and c.user_id == self.env.user))[:1]
        return {
            'definition_id': definition.id if definition else False,
            'configs': self._config_values(configs),
            'config': self._config_values(config)[0] if config else None,
            'can_schedule': bool(definition) and self.env.user.has_group(GROUP_EXPORT),
            'key': key,
            'title': definition.name if definition else tr(self.env, report_cls.title),
            'description': (definition.description or '') if definition else '',
            'category': definition.category_id.name if definition else '',
            'filters': report_cls.filter_descriptors(self.env),
            'periods': [[k, tr(self.env, label)] for k, label in PERIODS],
            'page_size': report_cls.page_size,
            'can_export': self.env.user.has_group(GROUP_EXPORT),
        }

    @api.model
    @api.readonly
    def run_report(self, key, filters=None, offset=0, limit=None, order=None):
        report_cls, definition = self._report_class(key)
        ctx = ReportContext(self.env, filters or {})
        report = report_cls(ctx)
        result = report.run(offset=max(int(offset or 0), 0),
                            limit=min(int(limit or report_cls.page_size), 500), order=order)
        if definition:
            result['header']['title'] = definition.name
        return result

    # ------------------------------------------------------------------
    # Exports
    # ------------------------------------------------------------------
    @api.model
    def _export(self, key, filters=None, order=None, file_format='xlsx'):
        """ (content, filename, mimetype): every row of the report as on screen, for this user. """
        if not self.env.user.has_group(GROUP_EXPORT):
            raise AccessError(self.env._("You are not allowed to export reports."))
        if file_format not in ('xlsx', 'pdf'):
            raise AccessError(self.env._("Unknown export format."))
        report_cls, definition = self._report_class(key)
        return export.export(self.env, report_cls, filters or {}, file_format, order=order,
                             title=definition.name if definition else None)

    @api.model
    def _describe(self, key, filters):
        """ Filters of a saved configuration / schedule in words (as the current user sees them). """
        report_cls = REPORTS.get(key)
        if not report_cls:
            return ''
        try:
            ctx = ReportContext(self.env, filters or {})
            return "\n".join(f"{label}: {value}" for label, value in export.describe_filters(self.env, report_cls, ctx))
        except AccessError:
            return ''

    # ------------------------------------------------------------------
    # Saved configurations
    # ------------------------------------------------------------------
    def _configs(self, key):
        """ Saved configurations of ``key`` the user may see (own + shared; record rules apply). """
        return self.env['afkary.report.config'].search([('report_key', '=', key)])

    def _config_values(self, configs):
        uid = self.env.user.id
        return [{'id': c.id, 'name': c.name, 'filters': c.filters or {}, 'order': c.order or None, 'shared': c.shared,
                 'is_default': c.is_default and c.user_id.id == uid, 'mine': c.user_id.id == uid,
                 'owner': c.user_id.name} for c in configs]

    @api.model
    def get_configs(self, key):
        self._report_class(key)
        return self._config_values(self._configs(key))

    @api.model
    def save_config(self, key, name, filters=None, order=None, shared=False, is_default=False, config_id=None):
        """ Create (or overwrite one of the user's own) saved configuration of ``key``. """
        self._report_class(key)
        name = (name or '').strip()
        if not name:
            raise UserError(self.env._("Give the configuration a name."))
        if not isinstance(filters or {}, dict):
            raise UserError(self.env._("Report filters must be a dictionary."))
        vals = {'name': name, 'filters': filters or {}, 'order': order or False, 'shared': bool(shared),
                'is_default': bool(is_default)}
        Config = self.env['afkary.report.config']
        if config_id:
            config = Config.browse(int(config_id)).exists()
            if not config or config.user_id != self.env.user or config.report_key != key:
                raise AccessError(self.env._("You can only overwrite your own configurations."))
            config.write(vals)
        else:
            config = Config.create(dict(vals, report_key=key))
        return config.id

    @api.model
    def delete_config(self, config_id):
        config = self.env['afkary.report.config'].browse(int(config_id)).exists()
        if config:
            if config.user_id != self.env.user and not self.env.user.has_group(GROUP_ADMIN):
                raise AccessError(self.env._("You can only delete your own configurations."))
            config.unlink()
        return True
