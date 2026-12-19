import logging
import secrets
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import email_normalize, split_every

_logger = logging.getLogger(__name__)

# mail.mail failure types that will not get better by retrying
PERMANENT_MAIL_FAILURES = {"mail_email_invalid", "mail_email_missing", "mail_bl", "mail_optout", "mail_dup"}
RETRY_DELAYS = [15, 60, 240, 720, 1440]  # minutes after attempt 1, 2, 3...


class ProductAlertNotification(models.Model):
    _name = "afkary.product.alert.notification"
    _description = "Product Alert Notification"
    _order = "create_date desc, id desc"

    alert_id = fields.Many2one("afkary.product.alert", required=True, index=True, ondelete="cascade")
    website_id = fields.Many2one(related="alert_id.website_id", store=True, index=True)
    company_id = fields.Many2one(related="alert_id.company_id", store=True)
    partner_id = fields.Many2one("res.partner", string="Customer", index=True, ondelete="set null")
    email = fields.Char()
    whatsapp_number = fields.Char()
    lang = fields.Char()
    product_tmpl_id = fields.Many2one("product.template", string="Product", index=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", string="Variant", ondelete="cascade")
    kind = fields.Selection(
        [
            ("price_drop", "Price Drop"),
            ("target_reached", "Target Price Reached"),
            ("back_in_stock", "Back in Stock"),
            ("digest", "Weekly Digest"),
        ],
        required=True, index=True,
    )
    channel = fields.Selection(
        [("email", "Email"), ("whatsapp", "WhatsApp"), ("website", "Website")],
        required=True, index=True,
    )
    state = fields.Selection(
        [
            ("digest", "Waiting for Digest"),
            ("pending", "Pending"),
            ("queued", "In Mail Queue"),
            ("sent", "Sent"),
            ("failed", "Failed"),
            ("cancelled", "Cancelled"),
        ],
        default="pending", required=True, index=True,
    )
    event_key = fields.Char(required=True, help="Identifies the price / stock event: one notification per event and channel.")
    currency_id = fields.Many2one("res.currency")
    old_price = fields.Monetary(string="Previous Price")
    new_price = fields.Monetary(string="New Price")
    target_price = fields.Monetary()
    # delivery
    attempt_count = fields.Integer(readonly=True)
    next_attempt_date = fields.Datetime(default=fields.Datetime.now, index=True)
    sent_date = fields.Datetime(string="Delivered On", readonly=True, index=True)
    error_message = fields.Text(readonly=True)
    mail_id = fields.Many2one("mail.mail", string="Email Message", ondelete="set null", index="btree_not_null", readonly=True)
    external_id = fields.Char(string="Provider Message ID", readonly=True)
    digest_id = fields.Many2one("afkary.product.alert.notification", string="Sent in Digest",
                                ondelete="set null", index="btree_not_null", readonly=True)
    digest_item_ids = fields.One2many("afkary.product.alert.notification", "digest_id", string="Digest Items")
    # engagement
    is_read = fields.Boolean(index=True)
    access_token = fields.Char(copy=False, index=True, readonly=True)
    click_count = fields.Integer(readonly=True)
    first_click_date = fields.Datetime(readonly=True)
    order_id = fields.Many2one("sale.order", string="Order After Alert", readonly=True, index="btree_not_null")
    order_amount = fields.Monetary(related="order_id.amount_total", currency_field="order_currency_id")
    order_currency_id = fields.Many2one(related="order_id.currency_id", string="Order Currency")

    _event_channel_unique = models.UniqueIndex(
        "(alert_id, event_key, channel)", "This alert was already notified for this event."
    )
    _queue_idx = models.Index("(state, channel, next_attempt_date)")

    @api.model_create_multi
    def create(self, vals_list):
        Alert = self.env["afkary.product.alert"].sudo()
        for vals in vals_list:
            vals.setdefault("access_token", secrets.token_urlsafe(24))
            alert = Alert.browse(vals.get("alert_id"))
            if alert:
                vals.setdefault("partner_id", alert.partner_id.id)
                vals.setdefault("email", alert.email)
                vals.setdefault("whatsapp_number", alert.whatsapp_number)
                vals.setdefault("lang", alert.lang)
                vals.setdefault("product_tmpl_id", alert.product_tmpl_id.id)
                vals.setdefault("product_id", alert.product_id.id)
        return super().create(vals_list)

    @api.depends("kind", "product_tmpl_id", "channel")
    def _compute_display_name(self):
        kinds = dict(self._fields["kind"]._description_selection(self.env))
        for notif in self:
            notif.display_name = f"{kinds.get(notif.kind, '')} – {(notif.product_id or notif.product_tmpl_id).display_name or ''}"

    # ------------------------------------------------------------------
    # Content helpers (mail templates, website bell, WhatsApp)
    # ------------------------------------------------------------------

    def _product(self):
        self.ensure_one()
        # customer-facing: no internal reference in names
        return (self.product_id or self.product_tmpl_id).sudo().with_context(display_default_code=False)

    def _base_url(self):
        self.ensure_one()
        return (self.website_id or self.alert_id.website_id).get_base_url()

    def _tracking_url(self):
        """Shop Now link: counts the click, then opens the product page."""
        self.ensure_one()
        return f"{self._base_url()}/product-alerts/go/{self.access_token}"

    def _image_url(self):
        self.ensure_one()
        product = self._product()
        model = product._name
        record = product
        if model == "product.product" and not product.image_variant_128:
            record, model = product.product_tmpl_id, "product.template"
        return f"{self._base_url()}/web/image/{model}/{record.id}/image_512"

    def _amount(self, field):
        self.ensure_one()
        return self.env["afkary.product.alert"]._format_amount(self[field], self.currency_id, self.lang)

    def _customer_name(self):
        self.ensure_one()
        partner = self.partner_id or self.alert_id.partner_id
        return partner.name if partner and partner.name else ""

    def _subject_line(self):
        """Short text for the website bell and WhatsApp fallback."""
        self.ensure_one()
        name = self._product().display_name
        if self.kind == "price_drop":
            return self.env._("%(product)s is now %(price)s (was %(old)s).",
                              product=name, price=self._amount("new_price"), old=self._amount("old_price"))
        if self.kind == "target_reached":
            return self.env._("%(product)s reached your target price: now %(price)s.",
                              product=name, price=self._amount("new_price"))
        if self.kind == "back_in_stock":
            return self.env._("%(product)s is back in stock.", product=name)
        return self.env._("Your weekly deals digest.")

    def _savings(self):
        self.ensure_one()
        if not self.old_price or self.old_price <= self.new_price:
            return ""
        pct = round((self.old_price - self.new_price) / self.old_price * 100)
        return self.env._("You save %(amount)s (%(pct)s%%)",
                          amount=self.env["afkary.product.alert"]._format_amount(
                              self.old_price - self.new_price, self.currency_id, self.lang),
                          pct=pct)

    def _company(self):
        self.ensure_one()
        return (self.website_id or self.alert_id.website_id).company_id

    def _logo_url(self):
        self.ensure_one()
        website = self.website_id or self.alert_id.website_id
        return f"{self._base_url()}/web/image/website/{website.id}/logo/300x80"

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------

    @api.model
    def _trigger_send(self):
        cron = self.env.ref("afkary_product_alerts.ir_cron_send_notifications", raise_if_not_found=False)
        if cron and cron.active:
            cron.sudo()._trigger()

    @api.model
    def _cron_send_notifications(self):
        """Deliver pending email / WhatsApp notifications in batches, with retries."""
        Alert = self.env["afkary.product.alert"]
        settings = Alert._afk_settings()
        self._reconcile_mail_states(settings)
        now = fields.Datetime.now()
        domain = [("state", "=", "pending"), ("channel", "in", ("email", "whatsapp")),
                  ("next_attempt_date", "<=", now)]
        ids = self.sudo().search(domain, order="next_attempt_date, id", limit=max(settings["batch_size"], 20) * 10).ids
        Alert._commit_progress(remaining=len(ids))
        sent_mail = False
        sent_today = self._sent_today_by_recipient()
        for batch in split_every(50, ids):
            for notif in self.sudo().browse(batch):
                if not notif._still_wanted(settings):
                    notif.write({"state": "cancelled", "error_message": notif.error_message or self.env._("No longer wanted (unsubscribed, paused or channel off).")})
                    continue
                key = notif._recipient_key()
                if settings["daily_limit"] and sent_today[key] >= settings["daily_limit"]:
                    notif.next_attempt_date = fields.Datetime.now() + timedelta(hours=24)
                    continue
                if notif.channel == "email":
                    notif._send_email()
                    sent_mail = True
                else:
                    notif._send_whatsapp(settings)
                sent_today[key] += 1
            Alert._commit_progress(len(batch))
        if sent_mail:
            self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()

    def _recipient_key(self):
        self.ensure_one()
        if self.channel == "whatsapp":
            return f"w:{self.whatsapp_number}"
        return "e:" + (email_normalize(self.email or "") or "")

    @api.model
    def _sent_today_by_recipient(self):
        since = fields.Datetime.now() - timedelta(hours=24)
        counts = defaultdict(int)
        for email, number, channel, count in self.sudo()._read_group(
            [("state", "in", ("sent", "queued")), ("channel", "in", ("email", "whatsapp")),
             ("sent_date", ">=", since)],
            ["email", "whatsapp_number", "channel"], ["__count"],
        ):
            key = f"w:{number}" if channel == "whatsapp" else "e:" + (email_normalize(email or "") or "")
            counts[key] += count
        return counts

    def _still_wanted(self, settings):
        """Respect unsubscribes, pauses, blacklists and channels turned off since the event."""
        self.ensure_one()
        alert = self.alert_id
        if alert.state not in ("active", "done") and self.kind != "digest":
            return False
        if self.channel == "email":
            if not settings["email_enabled"]:
                return False
            normalized = email_normalize(self.email or "")
            if normalized and self.env["mail.blacklist"].sudo().search_count([("email", "=", normalized)], limit=1):
                self.error_message = self.env._("Email address is blacklisted.")
                return False
        if self.channel == "whatsapp" and not (settings["whatsapp_enabled"] and alert.whatsapp_consent):
            return False
        return True

    def _mail_template(self):
        self.ensure_one()
        xmlid = {
            "price_drop": "afkary_product_alerts.mail_template_price_drop",
            "target_reached": "afkary_product_alerts.mail_template_target_reached",
            "back_in_stock": "afkary_product_alerts.mail_template_back_in_stock",
            "digest": "afkary_product_alerts.mail_template_digest",
        }[self.kind]
        return self.env.ref(xmlid)

    def _send_email(self):
        self.ensure_one()
        vals = {"attempt_count": self.attempt_count + 1, "error_message": False}
        mail = self.mail_id.sudo()
        if mail and mail.exists() and mail.state == "exception":
            # retry the same mail.mail: never two emails for one event
            mail.write({"state": "outgoing", "failure_reason": False, "failure_type": False})
            vals["state"] = "queued"
            self.write(vals)
            return
        template = self._mail_template().sudo()
        website = self.website_id or self.alert_id.website_id
        headers = {
            "List-Unsubscribe": f"<{self.alert_id._unsubscribe_url()}>",
            "X-Afkary-Alert": str(self.id),
        }
        try:
            mail_id = template.with_context(lang=self.lang or website.default_lang_id.code).send_mail(
                self.id, force_send=False, raise_exception=True,
                email_values={"headers": repr(headers), "auto_delete": False},
            )
        except Exception as e:  # noqa: BLE001 rendering or configuration error
            _logger.exception("Product alert notification %s: email rendering failed", self.id)
            self._register_failure(str(e), temporary=False)
            return
        vals.update(state="queued", mail_id=mail_id, sent_date=fields.Datetime.now())
        self.write(vals)

    def _send_whatsapp(self, settings):
        self.ensure_one()
        ok, message_id, error, temporary = self.env["afkary.product.alert.whatsapp"]._send_notification(self)
        self.attempt_count += 1
        if ok:
            self.write({"state": "sent", "sent_date": fields.Datetime.now(), "external_id": message_id,
                        "error_message": False})
        else:
            self._register_failure(error, temporary=temporary)

    def _register_failure(self, reason, temporary=True):
        """Failed attempt: retry later with a growing delay, or give up."""
        settings = self.env["afkary.product.alert"]._afk_settings()
        for notif in self:
            if temporary and notif.attempt_count < settings["retry_max"]:
                delay = RETRY_DELAYS[min(notif.attempt_count, len(RETRY_DELAYS)) - 1] if notif.attempt_count else RETRY_DELAYS[0]
                notif.write({
                    "state": "pending",
                    "error_message": reason,
                    "next_attempt_date": fields.Datetime.now() + timedelta(minutes=delay),
                })
            else:
                notif.write({"state": "failed", "error_message": reason})
            if notif.kind == "digest" and notif.state == "failed":
                notif.digest_item_ids.write({"state": "failed", "error_message": reason})

    def _on_mail_result(self, failure_type, failure_reason):
        """Called by mail.mail once the queue tried to send our email."""
        for notif in self.filtered(lambda n: n.state in ("queued", "pending")):
            if not failure_type:
                notif.write({"state": "sent", "sent_date": fields.Datetime.now(), "error_message": False})
                if notif.kind == "digest":
                    notif.digest_item_ids.write({"state": "sent", "sent_date": fields.Datetime.now()})
            else:
                notif._register_failure(
                    failure_reason or notif.mail_id.sudo().failure_reason or failure_type,
                    temporary=failure_type not in PERMANENT_MAIL_FAILURES,
                )

    @api.model
    def _reconcile_mail_states(self, settings):
        """Safety net: mails that failed or vanished without going through the hook."""
        queued = self.sudo().search([("state", "=", "queued"), ("channel", "=", "email")])
        for notif in queued:
            mail = notif.mail_id.sudo()
            if not mail or not mail.exists():
                # auto-deleted after sending (should not happen with auto_delete=False)
                notif.write({"state": "sent"})
            elif mail.state == "sent":
                notif._on_mail_result(False, False)
            elif mail.state == "exception":
                notif._on_mail_result(mail.failure_type or "unknown", mail.failure_reason)
            elif mail.state == "cancel":
                notif.write({"state": "cancelled", "error_message": mail.failure_reason or False})

    # ------------------------------------------------------------------
    # Weekly digest
    # ------------------------------------------------------------------

    @api.model
    def _cron_send_digest(self):
        """One email per customer with all the price drops of the week."""
        settings = self.env["afkary.product.alert"]._afk_settings()
        items = self.sudo().search([("state", "=", "digest"), ("channel", "=", "email")], order="id")
        if not items:
            return
        if not (settings["digest_enabled"] and settings["email_enabled"]):
            # digest turned off: send them one by one instead
            items.write({"state": "pending", "next_attempt_date": fields.Datetime.now()})
            self._trigger_send()
            return
        by_recipient = defaultdict(lambda: self.browse())
        for item in items:
            if item.alert_id.state not in ("active", "done"):
                item.write({"state": "cancelled", "error_message": self.env._("Unsubscribed")})
                continue
            key = (email_normalize(item.email or ""), item.website_id.id, item.lang)
            by_recipient[key] |= item
        for (_email, _website, _lang), group in by_recipient.items():
            # keep only the latest drop per product
            latest = {}
            for item in group.sorted("id"):
                latest[(item.product_tmpl_id.id, item.product_id.id)] = item
            keep = self.browse([i.id for i in latest.values()])
            (group - keep).write({"state": "cancelled", "error_message": self.env._("Superseded by a later price in the digest")})
            first = keep[0]
            digest = self.create({
                "alert_id": first.alert_id.id,
                "kind": "digest",
                "channel": "email",
                "state": "pending",
                "event_key": f"digest:{fields.Date.today()}:{first.id}",
                "currency_id": first.currency_id.id,
                "product_tmpl_id": first.product_tmpl_id.id,
            })
            keep.write({"digest_id": digest.id, "state": "queued"})
        self._trigger_send()

    # ------------------------------------------------------------------
    # Engagement
    # ------------------------------------------------------------------

    def _register_click(self):
        for notif in self.sudo():
            vals = {"click_count": notif.click_count + 1, "is_read": True}
            if not notif.first_click_date:
                vals["first_click_date"] = fields.Datetime.now()
            notif.write(vals)
            # the website bell copy of this event is read too
            self.sudo().search([("alert_id", "=", notif.alert_id.id), ("event_key", "=", notif.event_key),
                                ("channel", "=", "website"), ("is_read", "=", False)]).write({"is_read": True})

    @api.model
    def _attribute_orders(self, orders):
        """Link confirmed website orders to the alerts that preceded them."""
        settings = self.env["afkary.product.alert"]._afk_settings()
        since = fields.Datetime.now() - timedelta(days=settings["attribution_days"])
        for order in orders.filtered("website_id"):
            partner = order.partner_id.commercial_partner_id
            emails = {e for e in (email_normalize(order.partner_id.email or ""),
                                  email_normalize(partner.email or "")) if e}
            templates = order.order_line.product_id.product_tmpl_id
            if not templates:
                continue
            who = Domain("partner_id", "child_of", partner.id)
            if emails:
                who |= Domain("email", "in", list(emails))
            candidates = self.sudo().search(
                who & Domain([("product_tmpl_id", "in", templates.ids), ("state", "=", "sent"),
                              ("kind", "!=", "digest"), ("order_id", "=", False),
                              ("sent_date", ">=", since)]),
                order="sent_date desc",
            )
            seen = set()
            for notif in candidates:
                key = notif.product_tmpl_id.id
                if key in seen:
                    continue
                seen.add(key)
                notif.order_id = order

    # ------------------------------------------------------------------
    # Website bell
    # ------------------------------------------------------------------

    @api.model
    def _unread_count(self, partner):
        if not partner:
            return 0
        return self.sudo().search_count([
            ("partner_id", "=", partner.id), ("channel", "=", "website"), ("is_read", "=", False),
            ("state", "=", "sent"),
        ])

    def action_retry(self):
        for notif in self.filtered(lambda n: n.state in ("failed", "cancelled") and n.channel != "website"):
            notif.write({"state": "pending", "next_attempt_date": fields.Datetime.now(), "error_message": False})
        self._trigger_send()

    def action_cancel(self):
        self.filtered(lambda n: n.state in ("pending", "digest", "failed")).write({"state": "cancelled"})
