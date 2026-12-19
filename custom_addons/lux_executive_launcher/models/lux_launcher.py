import logging
from textwrap import shorten

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.tools import html2plaintext

_logger = logging.getLogger(__name__)

DEPARTMENTS = ('business', 'finance', 'operations', 'hr', 'customer', 'admin')

# module name -> (department, icon key). Descriptions are translated at runtime
# in ``_lux_app_catalog``. This only *describes* apps: which apps are shown is
# decided by the menus the current user can actually see.
APP_MAP = {
    # Business management
    'sale': ('business', 'sales'),
    'sale_management': ('business', 'sales'),
    'point_of_sale': ('business', 'pos'),
    'website': ('business', 'website'),
    'website_sale': ('business', 'website'),
    'project': ('business', 'project'),
    'planning': ('business', 'calendar'),
    'spreadsheet_dashboard': ('business', 'dashboards'),
    'calendar': ('business', 'calendar'),
    'event': ('business', 'calendar'),
    'knowledge': ('business', 'book'),
    'documents': ('business', 'book'),
    'website_slides': ('business', 'book'),
    'todo': ('business', 'check'),
    'project_todo': ('business', 'check'),
    'hr_timesheet': ('business', 'clock'),
    'timesheet_grid': ('business', 'clock'),
    # Finance & accounting
    'account': ('finance', 'invoicing'),
    'account_accountant': ('finance', 'accounting'),
    'accountant': ('finance', 'accounting'),
    'hr_expense': ('finance', 'expenses'),
    'payment': ('finance', 'invoicing'),
    # Operations
    'stock': ('operations', 'inventory'),
    'purchase': ('operations', 'purchase'),
    'mrp': ('operations', 'manufacturing'),
    'repair': ('operations', 'repairs'),
    'maintenance': ('operations', 'repairs'),
    'quality_control': ('operations', 'check'),
    'fleet': ('operations', 'fleet'),
    'mrp_plm': ('operations', 'manufacturing'),
    # Human resources
    'hr': ('hr', 'employees'),
    'hr_attendance': ('hr', 'attendances'),
    'hr_holidays': ('hr', 'timeoff'),
    'hr_recruitment': ('hr', 'recruitment'),
    'hr_skills': ('hr', 'employees'),
    'hr_appraisal': ('hr', 'employees'),
    'lunch': ('hr', 'lunch'),
    # Customer relations
    'crm': ('customer', 'crm'),
    'contacts': ('customer', 'contacts'),
    'mail': ('customer', 'discuss'),
    'helpdesk': ('customer', 'helpdesk'),
    'mass_mailing': ('customer', 'mailing'),
    'marketing_automation': ('customer', 'mailing'),
    'survey': ('customer', 'check'),
    'im_livechat': ('customer', 'discuss'),
    'utm': ('customer', 'link'),
    'link_tracker': ('customer', 'link'),
    # Administration
    'base': ('admin', 'settings'),
    'base_setup': ('admin', 'settings'),
    'pc_simplify_access_management': ('admin', None),  # no icon key: keeps its own icon and summary
}

# Category keywords used when an app is not in APP_MAP (custom / 3rd party apps).
CATEGORY_HINTS = (
    ('account', 'finance'), ('invoic', 'finance'), ('expense', 'finance'), ('payment', 'finance'),
    ('human', 'hr'), ('employee', 'hr'), ('payroll', 'hr'),
    ('inventory', 'operations'), ('manufactur', 'operations'), ('purchase', 'operations'),
    ('supply', 'operations'), ('stock', 'operations'),
    ('crm', 'customer'), ('marketing', 'customer'), ('helpdesk', 'customer'), ('service', 'customer'),
    ('sales', 'business'), ('website', 'business'), ('project', 'business'), ('productivity', 'business'),
)


class LuxLauncher(models.AbstractModel):
    """Read-only data provider for the Executive App Launcher.

    Every query below runs with the current user's environment: access rights
    and record rules apply. Optional modules are detected at runtime.
    """

    _name = 'lux.launcher'
    _description = 'Executive App Launcher Data'

    # ------------------------------------------------------------------
    # Catalogue
    # ------------------------------------------------------------------

    def _lux_app_descriptions(self):
        _ = self.env._
        return {
            'sales': _('Quotations, orders and revenue'),
            'pos': _('Retail checkout and sessions'),
            'website': _('Site, pages and online store'),
            'project': _('Projects, tasks and delivery'),
            'dashboards': _('Live business intelligence'),
            'calendar': _('Meetings and schedules'),
            'book': _('Knowledge and documents'),
            'clock': _('Time tracking and timesheets'),
            'invoicing': _('Invoices, bills and payments'),
            'accounting': _('Ledgers, reports and closing'),
            'expenses': _('Expense claims and approvals'),
            'inventory': _('Stock, warehouses and transfers'),
            'purchase': _('Vendors, RFQs and procurement'),
            'manufacturing': _('Production and bills of materials'),
            'repairs': _('Repair and maintenance orders'),
            'fleet': _('Vehicles and contracts'),
            'employees': _('People, teams and organisation'),
            'attendances': _('Check-ins and presence'),
            'timeoff': _('Leave requests and allocations'),
            'recruitment': _('Job positions and applicants'),
            'lunch': _('Team meals and orders'),
            'crm': _('Pipeline, leads and opportunities'),
            'contacts': _('Customers, vendors and partners'),
            'discuss': _('Team chat, channels and inbox'),
            'helpdesk': _('Tickets and customer care'),
            'mailing': _('Campaigns and audiences'),
            'link': _('Campaign links and tracking'),
            'check': _('Checklists and quality'),
            'settings': _('Company, users and configuration'),
            'apps': _('Install and manage applications'),
        }

    @api.model
    def _lux_module_of(self, menu, xmlid):
        web_icon = menu.web_icon or ''
        if ',' in web_icon and '/' in web_icon:
            return web_icon.split(',')[0]
        return (xmlid or '').split('.')[0]

    @api.model
    def _lux_app_meta(self):
        """Describe the root menus the user can see: department, icon and description."""
        # Same source as the web client's app list: root menus visible to the user.
        menus = self.env['ir.ui.menu'].get_user_roots()
        xmlids = menus.get_external_id()
        descriptions = self._lux_app_descriptions()
        modules = {menu.id: self._lux_module_of(menu, xmlids.get(menu.id)) for menu in menus}

        # Fallback text for unknown apps: the module summary, only if the user may read modules.
        summaries, categories = {}, {}
        Module = self.env['ir.module.module']
        unknown = {m for m in modules.values() if not APP_MAP.get(m, (None, None))[1]}
        if unknown and Module.has_access('read'):
            for mod in Module.search([('name', 'in', list(unknown))]):
                summaries[mod.name] = mod.summary
                # Full path ("sales / point of sale"), in English like CATEGORY_HINTS.
                names, category = [], mod.category_id.with_context(lang='en_US')
                while category:
                    names.append(category.name or '')
                    category = category.parent_id
                categories[mod.name] = ' / '.join(reversed(names)).lower()

        meta = {}
        for menu in menus:
            module = modules[menu.id]
            xmlid = xmlids.get(menu.id) or ''
            if xmlid == 'base.menu_management':
                department, icon = 'admin', 'apps'
            elif module in APP_MAP:
                department, icon = APP_MAP[module]
            else:
                category = categories.get(module, '')
                department = next((dep for hint, dep in CATEGORY_HINTS if hint in category), 'admin')
                icon = None
            meta[menu.id] = {
                'department': department,
                'icon': icon,
                'module': module,
                'description': descriptions.get(icon) or summaries.get(module) or '',
            }
        return meta

    # ------------------------------------------------------------------
    # Information panel
    # ------------------------------------------------------------------

    @api.model
    def _lux_safe(self, label, fn, default):
        try:
            with self.env.cr.savepoint():
                return fn()
        except AccessError:
            return default
        except Exception:  # noqa: BLE001 - one broken widget must never break the launcher
            _logger.exception("Executive launcher: could not load %s", label)
            return default

    @api.model
    def _lux_profile(self):
        user = self.env.user
        profile = {
            'name': user.name,
            'login': user.login,
            'email': user.email or '',
            'company': self.env.company.name,
            'company_id': self.env.company.id,
            'company_has_logo': not self.env.company.uses_default_logo,
            'job_title': '',
            'department': '',
            'employee_id': False,
            'member_since': fields.Date.to_string(user.create_date.date()) if user.create_date else False,
            'is_admin': user.has_group('base.group_system'),
            'tz': user.tz or '',
        }
        if 'employee_id' in user._fields:
            def employee_info():
                employee = user.employee_id
                return {
                    'name': employee.name or user.name,
                    'job_title': user.job_title or '',
                    'department': user.department_id.name or '',
                    'employee_id': employee.id or False,
                }
            profile.update(self._lux_safe('employee', employee_info, {}))
        return profile

    @api.model
    def _lux_activities(self, limit):
        Activity = self.env['mail.activity']
        today = fields.Date.context_today(self)
        domain = [('user_id', '=', self.env.uid)]
        due = Activity.search(domain + [('date_deadline', '<=', today)], order='date_deadline asc, id asc', limit=limit)
        planned = Activity.search(domain + [('date_deadline', '>', today)], order='date_deadline asc, id asc', limit=limit)

        def fmt(act):
            return {
                'id': act.id,
                'summary': act.summary or act.activity_type_id.name or '',
                'type': act.activity_type_id.name or '',
                'icon': act.icon or 'fa-clock-o',
                'record': act.res_name or '',
                'res_model': act.res_model or False,
                'res_id': act.res_id or False,
                'deadline': fields.Date.to_string(act.date_deadline),
                'state': 'overdue' if act.date_deadline < today else ('today' if act.date_deadline == today else 'planned'),
            }
        counts = {
            'overdue': Activity.search_count(domain + [('date_deadline', '<', today)]),
            'today': Activity.search_count(domain + [('date_deadline', '=', today)]),
            'planned': Activity.search_count(domain + [('date_deadline', '>', today)]),
        }
        return [fmt(a) for a in due], [fmt(a) for a in planned], counts

    @api.model
    def _lux_tasks(self, limit):
        if 'project.task' not in self.env:
            return []
        Task = self.env['project.task']
        if not Task.has_access('read'):
            return []
        domain = [('user_ids', 'in', self.env.uid)]
        if 'is_closed' in Task._fields:
            domain.append(('is_closed', '=', False))
        tasks = Task.search(domain, order='date_deadline asc, priority desc, id desc', limit=limit)
        return [{
            'id': t.id,
            'name': t.name,
            'project': t.project_id.name or '',
            'deadline': fields.Datetime.to_string(t.date_deadline) if t.date_deadline else False,
            'res_model': 'project.task',
            'res_id': t.id,
        } for t in tasks]

    @api.model
    def _lux_meetings(self, limit):
        if 'calendar.event' not in self.env:
            return []
        Event = self.env['calendar.event']
        if not Event.has_access('read'):
            return []
        events = Event.search([
            ('partner_ids', 'in', self.env.user.partner_id.id),
            ('stop', '>=', fields.Datetime.now()),
        ], order='start asc', limit=limit)
        return [{
            'id': e.id,
            'name': e.name,
            'start': fields.Datetime.to_string(e.start),
            'stop': fields.Datetime.to_string(e.stop),
            'allday': e.allday,
            'location': e.location or '',
            'res_model': 'calendar.event',
            'res_id': e.id,
        } for e in events]

    @api.model
    def _lux_message_dict(self, msg):
        text = html2plaintext(msg.body or '') if msg.body else ''
        if not text and msg.subtype_id:
            text = msg.subtype_id.name or ''
        return {
            'id': msg.id,
            'author': msg.author_id.name or msg.email_from or '',
            'author_id': msg.author_id.id or False,
            'subject': msg.subject or msg.record_name or '',
            'record': msg.record_name or '',
            'preview': shorten(' '.join(text.split()), 140, placeholder='…'),
            'date': fields.Datetime.to_string(msg.date),
            'res_model': msg.model or False,
            'res_id': msg.res_id or False,
        }

    @api.model
    def _lux_notifications(self, limit):
        Message = self.env['mail.message']
        domain = [('needaction', '=', True)]
        messages = Message.search(domain, order='id desc', limit=limit)
        return [self._lux_message_dict(m) for m in messages], Message.search_count(domain)

    @api.model
    def _lux_updates(self, limit):
        Message = self.env['mail.message']
        messages = Message.search([
            ('message_type', 'in', ['comment', 'notification', 'auto_comment']),
            ('model', '!=', False),
            ('model', 'not in', ['discuss.channel', 'mail.channel', 'res.users']),
            ('res_id', '!=', False),
        ], order='id desc', limit=limit)
        return [self._lux_message_dict(m) for m in messages]

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    @api.model
    def get_launcher_data(self):
        limit = 6
        due, planned, counts = self._lux_safe('activities', lambda: self._lux_activities(limit), ([], [], {}))
        notifications, notif_count = self._lux_safe('notifications', lambda: self._lux_notifications(limit), ([], 0))
        return {
            'profile': self._lux_profile(),
            'apps': self._lux_safe('apps', self._lux_app_meta, {}),
            'preferences': self.env['lux.launcher.app.pref'].lux_get_preferences(),
            'activities': due,
            'activity_counts': counts,
            'pending': planned,
            'tasks': self._lux_safe('tasks', lambda: self._lux_tasks(limit), []),
            'meetings': self._lux_safe('meetings', lambda: self._lux_meetings(limit), []),
            'notifications': notifications,
            'notification_count': notif_count,
            'updates': self._lux_safe('updates', lambda: self._lux_updates(limit), []),
            'has_calendar': 'calendar.event' in self.env,
            'has_project': 'project.task' in self.env,
        }
