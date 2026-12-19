import base64
import logging

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from ..services import export
from ..services.registry import REPORTS
from .report_engine import GROUP_EXPORT

_logger = logging.getLogger(__name__)


class AfkaryReportSchedule(models.Model):
    """ A report emailed automatically to authorised Odoo users.

    Each recipient receives the report computed with *their own* Odoo access
    rights, record rules and companies, never the sender's: a schedule cannot
    show anyone data they could not open themselves. Recipients must be
    internal users allowed to open and export the report.
    """
    _name = 'afkary.report.schedule'
    _description = 'Scheduled Report Email'
    _order = 'next_run, id'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    definition_id = fields.Many2one('afkary.report.definition', string='Report', required=True, ondelete='cascade',
                                    index=True)
    report_key = fields.Char(related='definition_id.key', store=True)
    config_id = fields.Many2one('afkary.report.config', string='Saved Configuration', ondelete='set null',
                                domain="[('report_key', '=', report_key)]",
                                help="When set, the configuration's current filters are used at each sending.")
    filters = fields.Json(default=dict)
    order = fields.Char(string='Sort Order')
    filters_summary = fields.Text(compute='_compute_filters_summary')
    user_id = fields.Many2one('res.users', string='Owner', required=True, default=lambda self: self.env.user,
                              index=True, ondelete='cascade')
    recipient_ids = fields.Many2many('res.users', 'afkary_report_schedule_user_rel', 'schedule_id', 'user_id',
                                     string='Recipients', domain=[('share', '=', False)])
    file_format = fields.Selection([('pdf', 'PDF'), ('xlsx', 'Excel'), ('both', 'PDF and Excel')],
                                   string='Format', required=True, default='pdf')
    interval_number = fields.Integer(string='Every', required=True, default=1)
    interval_type = fields.Selection([('days', 'Days'), ('weeks', 'Weeks'), ('months', 'Months')],
                                     required=True, default='weeks')
    next_run = fields.Datetime(string='Next Sending', required=True, index=True,
                               default=lambda self: fields.Datetime.now() + relativedelta(hours=1))
    last_run = fields.Datetime(string='Last Sent', readonly=True)
    last_status = fields.Text(readonly=True)

    _interval_positive = models.Constraint('CHECK(interval_number > 0)', 'The interval must be positive.')

    @api.depends('report_key', 'filters', 'config_id.filters')
    def _compute_filters_summary(self):
        for schedule in self:
            schedule.filters_summary = self.env['afkary.report.engine']._describe(
                schedule.report_key, schedule._effective_filters()) if schedule.report_key else False

    @api.onchange('config_id')
    def _onchange_config_id(self):
        if self.config_id:
            self.filters = dict(self.config_id.filters or {})
            self.order = self.config_id.order

    def _effective_filters(self):
        self.ensure_one()
        return dict(self.config_id.filters or {}) if self.config_id else dict(self.filters or {})

    # ------------------------------------------------------------------
    # Authorisation
    # ------------------------------------------------------------------
    @api.model
    def _may_receive(self, definition, user):
        """ (allowed, reason) for ``user`` receiving ``definition`` by email. """
        if user.share or not user.active:
            return False, self.env._("%s is not an active internal user.", user.name)
        if not user.email:
            return False, self.env._("%s has no email address.", user.name)
        if not user.has_group(GROUP_EXPORT):
            return False, self.env._("%s is not allowed to export reports.", user.name)
        if not definition._user_can_open(user):
            return False, self.env._("%(user)s is not authorised for the report %(report)s.",
                                     user=user.name, report=definition.name)
        return True, ''

    @api.model
    def _owner_allowed(self, definition, owner):
        return owner.active and owner.has_group(GROUP_EXPORT) and definition._user_can_open(owner)

    @api.constrains('definition_id', 'recipient_ids', 'user_id')
    def _check_authorised(self):
        for schedule in self:
            definition = schedule.definition_id.sudo()
            if not self._owner_allowed(definition, schedule.user_id):
                raise ValidationError(self.env._("The owner of a scheduled report must be allowed to open and export it."))
            if not schedule.recipient_ids:
                raise ValidationError(self.env._("Add at least one recipient."))
            for user in schedule.recipient_ids:
                allowed, reason = self._may_receive(definition, user)
                if not allowed:
                    raise ValidationError(self.env._("Only authorised recipients may receive this report: %s", reason))

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------
    def _recipient_env(self, user):
        """ The recipient's own environment: their rights, companies, language and time zone. """
        companies = user.company_id | user.company_ids
        return self.env(user=user.id, su=False, context={
            'allowed_company_ids': companies.ids, 'tz': user.tz or 'UTC', 'lang': user.lang or 'en_US',
        })

    def _render_for(self, user):
        """ [(filename, content, mimetype)] and the email body, computed as ``user``. """
        self.ensure_one()
        env = self._recipient_env(user)
        definition = env['afkary.report.definition'].browse(self.definition_id.id)
        report_cls = REPORTS[definition.sudo().key]
        filters, title = self._effective_filters(), definition.sudo().with_context(lang=user.lang).name
        files, payload = [], None
        formats = ('pdf', 'xlsx') if self.file_format == 'both' else (self.file_format,)
        for fmt in formats:
            content, name, mimetype = export.export(env, report_cls, filters, fmt, order=self.order, title=title)
            files.append((name, content, mimetype))
        payload = export.run_full(env, report_cls, filters, self.order, row_limit=1, title=title)
        body = export.summary_html(env, payload, env._("Hello %(name)s, here is your scheduled report \"%(report)s\".",
                                                     name=user.name, report=title))
        return files, body, title, payload

    def _send(self):
        for schedule in self:
            definition = schedule.definition_id.sudo()
            if not definition.is_available:
                schedule.last_status = self.env._("Not sent: %s", definition.unavailable_reason or '')
                continue
            if not self._owner_allowed(definition, schedule.user_id):  # the owner lost the right since saving
                schedule.last_status = self.env._("Not sent: the owner %s is no longer allowed to open and export "
                                                  "this report.", schedule.user_id.name)
                continue
            log = []
            for user in schedule.recipient_ids:
                allowed, reason = self._may_receive(definition, user)
                if not allowed:  # rights changed since the schedule was saved
                    log.append(self.env._("Skipped: %s", reason))
                    continue
                try:
                    with self.env.cr.savepoint():  # a failure for one recipient must not affect the others
                        files, body, title, payload = schedule._render_for(user)
                except (AccessError, UserError) as error:
                    log.append(self.env._("Not sent to %(user)s: %(error)s", user=user.name, error=error.args[0] if error.args else ''))
                    continue
                except Exception:
                    _logger.exception("Scheduled report %s: rendering for user %s failed", schedule.id, user.id)
                    log.append(self.env._("Not sent to %s: unexpected error, see the server log.", user.name))
                    continue
                Mail = self.env['mail.mail'].sudo()
                mail = Mail.create({
                    'subject': f"{title} – {payload['header'].get('snapshot_label') or payload['header']['period_label']}",
                    'body_html': body,
                    'email_from': (schedule.user_id.email_formatted or self.env.company.email_formatted
                                   or self.env.user.email_formatted),
                    'recipient_ids': [(4, user.partner_id.id)],
                    'auto_delete': True,
                })
                # attachments belong to the (admin-only) mail, never to the schedule: the owner must not read
                # what each recipient's own rights produced
                attachments = self.env['ir.attachment'].sudo().create([{
                    'name': name, 'raw': content, 'mimetype': mimetype, 'res_model': 'mail.mail', 'res_id': mail.id,
                } for name, content, mimetype in files])
                mail.attachment_ids = [(6, 0, attachments.ids)]
                log.append(self.env._("Queued for %s", user.name))
            schedule.write({'last_run': fields.Datetime.now(), 'last_status': "\n".join(log)})

    def _advance(self):
        now = fields.Datetime.now()
        for schedule in self:
            step = relativedelta(**{schedule.interval_type: schedule.interval_number})
            next_run = schedule.next_run
            while next_run <= now:
                next_run += step
            schedule.next_run = next_run

    def action_send_now(self):
        self._send()
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': self.env._("Scheduled report"), 'message': "\n".join(self.mapped('last_status')) or '',
            'type': 'info', 'sticky': False, 'next': {'type': 'ir.actions.act_window_close'}}}

    @api.model
    def _cron_send_due(self, batch_size=20):
        """ Send the due schedules, a batch at a time. In a real cron run every schedule is committed
        once sent (it is never sent twice) and the cron comes back at once while some remain due. """
        domain = [('next_run', '<=', fields.Datetime.now())]
        in_cron = bool(self.env.context.get('ir_cron_progress_id'))
        if in_cron:
            self.env['ir.cron']._commit_progress(remaining=self.search_count(domain))
        for schedule in self.search(domain, limit=batch_size):
            try:
                with self.env.cr.savepoint():
                    schedule._send()
            except Exception:  # one broken schedule must not block the others
                _logger.exception("Scheduled report %s failed", schedule.id)
                schedule.last_status = self.env._("Failed: see the server log.")
            schedule._advance()
            if in_cron and not self.env['ir.cron']._commit_progress(1):
                break  # out of cron time: the rest goes in the next run
        return True
