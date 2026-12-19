import hashlib
import logging
import re
import secrets
from collections import defaultdict
from datetime import timedelta

from psycopg2 import errors as pg_errors

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Domain
from odoo.tools import SQL, email_normalize, format_amount, split_every

_logger = logging.getLogger(__name__)

PARAM = "afkary_product_alerts."

# key: (type, default)
SETTINGS = {
    "price_drop_enabled": (bool, True),
    "back_in_stock_enabled": (bool, True),
    "email_enabled": (bool, True),
    "website_enabled": (bool, True),
    "whatsapp_enabled": (bool, False),
    "digest_enabled": (bool, True),
    "guest_confirmation": (bool, True),
    "show_card_bell": (bool, True),
    "show_price_history": (bool, True),
    "min_drop_percent": (float, 0.0),
    "cooldown_hours": (int, 12),
    "daily_limit": (int, 10),
    "max_alerts_per_subscriber": (int, 100),
    "rate_limit_per_hour": (int, 20),
    "retry_max": (int, 4),
    "full_recheck_hours": (int, 6),
    "batch_size": (int, 200),
    "attribution_days": (int, 14),
    "history_days": (int, 180),
}

ACTIVE_STATES = ("pending", "active", "paused", "done")
WHATSAPP_RE = re.compile(r"^\+?[0-9]{8,15}$")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize_whatsapp(number):
    """'+965 1234-5678' / '00965…' / Arabic digits -> '96512345678' (digits only, E.164 without +)."""
    if not number:
        return ""
    number = number.translate(_ARABIC_DIGITS).strip()
    digits = re.sub(r"[^\d+]", "", number)
    if digits.startswith("00"):
        digits = digits[2:]
    digits = digits.lstrip("+")
    if not WHATSAPP_RE.match(digits):
        return ""
    return digits


class ProductAlert(models.Model):
    _name = "afkary.product.alert"
    _description = "Product Alert Subscription"
    _order = "create_date desc, id desc"

    # --- Who -----------------------------------------------------------
    website_id = fields.Many2one("website", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(related="website_id.company_id", store=True, index=True)
    partner_id = fields.Many2one(
        "res.partner", string="Customer", index=True, ondelete="cascade",
        help="Empty for guest subscriptions made with an email address only.",
    )
    email = fields.Char(required=True, help="Address the email alerts are sent to.")
    subscriber_key = fields.Char(
        compute="_compute_subscriber_key", store=True, index=True, readonly=True,
        help="Customer or normalized guest email: one subscription per key, product and type.",
    )
    is_guest = fields.Boolean(compute="_compute_subscriber_key", store=True)
    lang = fields.Char(string="Language", help="Language of the alerts (customer language at subscription).")
    whatsapp_number = fields.Char(string="WhatsApp Number", help="Digits only, with country code.")
    whatsapp_consent = fields.Boolean(string="WhatsApp Consent")
    whatsapp_consent_date = fields.Datetime(readonly=True)

    # --- What ----------------------------------------------------------
    product_tmpl_id = fields.Many2one(
        "product.template", string="Product", required=True, index=True, ondelete="cascade"
    )
    product_id = fields.Many2one(
        "product.product", string="Variant", index=True, ondelete="cascade",
        help="Empty: any variant of the product (the price and availability shown on product cards).",
    )
    alert_type = fields.Selection(
        [("price_drop", "Price Drop"), ("back_in_stock", "Back in Stock")],
        required=True, index=True,
    )
    delivery_mode = fields.Selection(
        [("instant", "Instant"), ("digest", "Weekly Digest")], default="instant", required=True,
        help="Weekly Digest: price drops are grouped in one email a week. Target price "
             "and back-in-stock alerts are always sent at once.",
    )
    state = fields.Selection(
        [
            ("pending", "Awaiting Confirmation"),
            ("active", "Active"),
            ("paused", "Paused"),
            ("done", "Completed"),
            ("cancelled", "Unsubscribed"),
        ],
        default="active", required=True, index=True,
    )

    # --- Prices --------------------------------------------------------
    pricelist_id = fields.Many2one(
        "product.pricelist", ondelete="set null",
        help="Pricelist the customer had when subscribing. Logged-in customers always get their "
             "current pricelist.",
    )
    fiscal_position_id = fields.Many2one("account.fiscal.position", ondelete="set null")
    currency_id = fields.Many2one("res.currency", required=True)
    subscription_price = fields.Monetary(readonly=True, help="Website price when subscribing.")
    target_price = fields.Monetary(help="Empty: any price decrease.")
    current_price = fields.Monetary(string="Last Checked Price", readonly=True)
    reference_price = fields.Monetary(
        readonly=True,
        help="Lowest price the customer already knows (subscription or last alert). Only a price "
             "below it can trigger a new alert.",
    )
    last_notified_price = fields.Monetary(readonly=True)
    target_reached = fields.Boolean(readonly=True)
    target_reached_date = fields.Datetime(readonly=True)
    is_available = fields.Boolean(string="Available", readonly=True)

    # --- Engine --------------------------------------------------------
    needs_check = fields.Boolean(index=True, readonly=True, copy=False)
    last_checked_date = fields.Datetime(readonly=True, copy=False)
    last_notified_date = fields.Datetime(readonly=True, copy=False)
    event_count = fields.Integer(readonly=True, copy=False)
    notification_ids = fields.One2many("afkary.product.alert.notification", "alert_id")
    notification_count = fields.Integer(compute="_compute_notification_count")
    access_token = fields.Char(copy=False, index=True, groups="base.group_system,afkary_product_alerts.group_alert_manager")
    source = fields.Selection(
        [("product_page", "Product Page"), ("product_card", "Product Card"),
         ("portal", "My Account"), ("backend", "Backend"), ("import", "Odoo Stock Notification")],
        default="backend",
    )
    ip_hash = fields.Char(readonly=True, copy=False, index=True)
    confirmed_date = fields.Datetime(readonly=True, copy=False)
    unsubscribed_date = fields.Datetime(readonly=True, copy=False)

    _subscription_unique = models.UniqueIndex(
        "(website_id, product_tmpl_id, COALESCE(product_id, 0), alert_type, subscriber_key)",
        "This customer already follows this product for this alert type: update that subscription instead.",
    )
    _check_due_idx = models.Index("(state, alert_type, needs_check, last_checked_date)")
    _target_positive = models.Constraint(
        "CHECK (target_price IS NULL OR target_price >= 0)", "The target price cannot be negative."
    )

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------

    @api.depends("partner_id", "email")
    def _compute_subscriber_key(self):
        for alert in self:
            alert.is_guest = not alert.partner_id
            if alert.partner_id:
                alert.subscriber_key = f"p{alert.partner_id.id}"
            else:
                alert.subscriber_key = "e:" + (email_normalize(alert.email or "") or (alert.email or "").strip().lower())

    @api.depends("product_tmpl_id", "product_id", "alert_type")
    def _compute_display_name(self):
        labels = dict(self._fields["alert_type"]._description_selection(self.env))
        for alert in self:
            product = alert.product_id or alert.product_tmpl_id
            alert.display_name = f"{product.display_name} – {labels.get(alert.alert_type, '')}"

    def _compute_notification_count(self):
        counts = dict(self.env["afkary.product.alert.notification"]._read_group(
            [("alert_id", "in", self.ids), ("channel", "!=", "website")], ["alert_id"], ["__count"]
        ))
        for alert in self:
            alert.notification_count = counts.get(alert, 0)

    @api.constrains("product_id", "product_tmpl_id")
    def _check_variant(self):
        for alert in self:
            if alert.product_id and alert.product_id.product_tmpl_id != alert.product_tmpl_id:
                raise ValidationError(self.env._("The variant must belong to the product."))

    @api.constrains("email")
    def _check_email(self):
        for alert in self:
            if not email_normalize(alert.email or ""):
                raise ValidationError(self.env._("Please enter a valid email address."))

    @api.constrains("whatsapp_number", "whatsapp_consent")
    def _check_whatsapp(self):
        for alert in self:
            if alert.whatsapp_number and not WHATSAPP_RE.match(alert.whatsapp_number):
                raise ValidationError(self.env._("Please enter a valid WhatsApp number with its country code."))

    # ------------------------------------------------------------------
    # ORM
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault("access_token", secrets.token_urlsafe(24))
            if vals.get("email"):
                vals["email"] = vals["email"].strip()
            if vals.get("product_id") and not vals.get("product_tmpl_id"):
                vals["product_tmpl_id"] = self.env["product.product"].browse(vals["product_id"]).product_tmpl_id.id
            if vals.get("whatsapp_number"):
                vals["whatsapp_number"] = normalize_whatsapp(vals["whatsapp_number"]) or vals["whatsapp_number"]
            if vals.get("whatsapp_consent"):
                vals.setdefault("whatsapp_consent_date", fields.Datetime.now())
            if not vals.get("currency_id") and vals.get("website_id"):
                website = self.env["website"].browse(vals["website_id"])
                pricelist = self.env["product.pricelist"].browse(vals.get("pricelist_id"))
                vals["currency_id"] = (pricelist.currency_id or website.company_id.currency_id).id
            if vals.get("state", "active") == "active":
                vals.setdefault("confirmed_date", fields.Datetime.now())
        alerts = super().create(vals_list)
        alerts._init_baseline()
        return alerts

    def write(self, vals):
        if vals.get("whatsapp_number"):
            vals["whatsapp_number"] = normalize_whatsapp(vals["whatsapp_number"]) or vals["whatsapp_number"]
        if vals.get("whatsapp_consent"):
            vals.setdefault("whatsapp_consent_date", fields.Datetime.now())
        if "target_price" in vals:
            vals.setdefault("target_reached", False)
            vals.setdefault("needs_check", True)
        if vals.get("state") == "cancelled":
            vals.setdefault("unsubscribed_date", fields.Datetime.now())
        if vals.get("state") == "active":
            vals.setdefault("needs_check", True)
        res = super().write(vals)
        if vals.get("needs_check"):
            self._trigger_check()
        return res

    def _init_baseline(self):
        """Store the current website price and availability as the starting point."""
        for alert in self:
            snap = alert._snapshot()
            vals = {
                "is_available": snap["available"],
                "last_checked_date": fields.Datetime.now(),
            }
            if snap["price"] is not None:
                vals.update(
                    subscription_price=alert.subscription_price or snap["price"],
                    current_price=snap["price"],
                    reference_price=alert.reference_price or snap["price"],
                )
            super(ProductAlert, alert).write(vals)

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    @api.model
    def _afk_settings(self):
        ICP = self.env["ir.config_parameter"].sudo()
        res = {}
        for key, (kind, default) in SETTINGS.items():
            if kind is bool:
                res[key] = ICP.get_bool(PARAM + key, default)
            elif kind is int:
                res[key] = ICP.get_int(PARAM + key, default)
            else:
                res[key] = ICP.get_float(PARAM + key, default)
        return res

    @api.model
    def _enabled_types(self, settings=None):
        settings = settings or self._afk_settings()
        return [t for t, key in (("price_drop", "price_drop_enabled"), ("back_in_stock", "back_in_stock_enabled"))
                if settings[key]]

    # ------------------------------------------------------------------
    # Price & availability
    # ------------------------------------------------------------------

    def _resolve_pricing(self):
        """(pricelist, fiscal position) the customer gets on the website now."""
        self.ensure_one()
        Pricing = self.env["afkary.product.alert.pricing"]
        partner = self.partner_id.sudo()
        pricelist = Pricing._pricelist_for_partner(self.website_id, partner, fallback=self.pricelist_id)
        if partner:
            fpos = Pricing._fiscal_position_for_partner(self.website_id, partner)
        else:
            fpos = self.fiscal_position_id or Pricing._fiscal_position_for_partner(self.website_id, None)
        return pricelist, fpos

    def _snapshot(self):
        self.ensure_one()
        pricelist, fpos = self._resolve_pricing()
        record = self.product_id or self.product_tmpl_id
        return self.env["afkary.product.alert.pricing"]._get_snapshots(
            self.website_id, pricelist, fpos, record
        )[record.id]

    # ------------------------------------------------------------------
    # Event hooks (called from product / pricelist / stock overrides)
    # ------------------------------------------------------------------

    @api.model
    def _mark_dirty(self, template_ids=None, product_ids=None, pricelist_ids=None, alert_type=None):
        """Flag the matching active alerts for the next engine run and wake the engine up.

        One indexed UPDATE: cheap enough for stock moves and price writes.
        """
        conditions = []
        if template_ids:
            conditions.append(SQL("product_tmpl_id = ANY(%s)", list(template_ids)))
        if product_ids:
            conditions.append(SQL("product_id = ANY(%s)", list(product_ids)))
        if pricelist_ids:
            conditions.append(SQL("pricelist_id = ANY(%s) OR partner_id IS NOT NULL", list(pricelist_ids)))
        if not conditions:
            return 0
        where = SQL(" OR ").join(SQL("(%s)", c) for c in conditions)
        type_filter = SQL("AND alert_type = %s", alert_type) if alert_type else SQL()
        # pending ORM writes (e.g. needs_check=False from the engine) must not overwrite the flag
        self.env["afkary.product.alert"].flush_model()
        self.env.cr.execute(SQL(
            """UPDATE afkary_product_alert SET needs_check = TRUE
                WHERE state = 'active' AND needs_check IS NOT TRUE AND (%s) %s""",
            where, type_filter,
        ))
        count = self.env.cr.rowcount
        if count:
            self.invalidate_model(["needs_check"])
            self._trigger_check()
        return count

    @api.model
    def _trigger_check(self):
        cron = self.env.ref("afkary_product_alerts.ir_cron_check_alerts", raise_if_not_found=False)
        if cron and cron.active:
            cron.sudo()._trigger(fields.Datetime.now() + timedelta(minutes=1))

    # ------------------------------------------------------------------
    # Engine
    # ------------------------------------------------------------------

    @api.model
    def _cron_check_alerts(self):
        """Compare the website price / availability of followed products with what each
        subscriber last saw, and queue notifications.

        Only alerts flagged by an event, or not checked for `full_recheck_hours`
        (time-limited pricelist rules, currency rates...), are evaluated. Prices are
        computed once per (website, pricelist, fiscal position, product), not per subscriber.
        """
        settings = self._afk_settings()
        types = self._enabled_types(settings)
        if not types:
            return
        self._mark_pricelist_windows_dirty()
        stale = fields.Datetime.now() - timedelta(hours=max(settings["full_recheck_hours"], 1))
        domain = Domain([("state", "=", "active"), ("alert_type", "in", types)]) & (
            Domain("needs_check", "=", True)
            | Domain("last_checked_date", "=", False)
            | Domain("last_checked_date", "<", stale)
        )
        ids = self.sudo().search(domain, order="website_id, product_tmpl_id, product_id, id").ids
        self._commit_progress(remaining=len(ids))
        created = 0
        for batch in split_every(max(settings["batch_size"], 20), ids):
            created += self.sudo().browse(batch)._evaluate(settings)
            self._commit_progress(len(batch))
        if created:
            self.env["afkary.product.alert.notification"]._trigger_send()

    @api.model
    def _commit_progress(self, processed=0, *, remaining=None):
        """Commit per batch inside the cron only (never in tests or interactive calls)."""
        if self.env.context.get("ir_cron_progress_id"):
            return self.env["ir.cron"]._commit_progress(processed, remaining=remaining)
        return 0

    @api.model
    def _mark_pricelist_windows_dirty(self):
        """Pricelist rules with a start/end date change prices without any write."""
        ICP = self.env["ir.config_parameter"].sudo()
        now = fields.Datetime.now()
        last = fields.Datetime.to_datetime(ICP.get_str(PARAM + "last_window_check", "")) or (now - timedelta(days=1))
        items = self.env["product.pricelist.item"].sudo().with_context(active_test=False).search(
            Domain("date_start", ">", last) & Domain("date_start", "<=", now)
            | Domain("date_end", ">", last) & Domain("date_end", "<=", now)
        )
        if items:
            self._mark_dirty(pricelist_ids=items.pricelist_id.ids, alert_type="price_drop")
        ICP.set_str(PARAM + "last_window_check", fields.Datetime.to_string(now))

    def _evaluate(self, settings):
        """Evaluate a batch of alerts. Return the number of notifications created."""
        Pricing = self.env["afkary.product.alert.pricing"]
        now = fields.Datetime.now()
        # 1. group by pricing context, compute each product once
        groups = defaultdict(lambda: self.browse())
        resolved = {}
        for alert in self:
            pricelist, fpos = alert._resolve_pricing()
            resolved[alert.id] = (pricelist, fpos)
            groups[(alert.website_id, pricelist, fpos)] |= alert
        snapshots = {}
        for (website, pricelist, fpos), alerts in groups.items():
            variants = alerts.product_id
            templates = alerts.filtered(lambda a: not a.product_id).product_tmpl_id
            for model_records in (variants, templates):
                if not model_records:
                    continue
                for rec_id, snap in Pricing._get_snapshots(website, pricelist, fpos, model_records).items():
                    snapshots[(website.id, pricelist.id, fpos.id, model_records._name, rec_id)] = snap
            self.env["afkary.product.price.history"]._record_from_snapshots(
                website, pricelist, fpos, variants, snapshots
            )

        # 2. compare with what each subscriber already knows
        created = 0
        for alert in self:
            pricelist, fpos = resolved[alert.id]
            record = alert.product_id or alert.product_tmpl_id
            snap = snapshots[(alert.website_id.id, pricelist.id, fpos.id, record._name, record.id)]
            events, vals = alert._compare(snap, settings, now)
            vals.update(needs_check=False, last_checked_date=now)
            if pricelist and pricelist != alert.pricelist_id:
                vals["pricelist_id"] = pricelist.id
            if snap["currency"] != alert.currency_id:
                # different currency: restart from the current price, no comparison possible
                vals.update(currency_id=snap["currency"].id, reference_price=snap["price"] or 0.0,
                            target_price=False)
                events = []
            for kind in events:
                created += alert._create_notifications(kind, snap, settings)
            if events:
                vals.update(last_notified_date=now)
            super(ProductAlert, alert).write(vals)
        return created

    def _compare(self, snap, settings, now):
        """Return (event kinds to notify, values to write) for one alert."""
        self.ensure_one()
        currency = snap["currency"]
        vals = {"is_available": snap["available"]}
        price = snap["price"]
        if price is not None:
            vals["current_price"] = price
        events = []

        if self.alert_type == "back_in_stock":
            if snap["available"] and not self.is_available:
                events.append("back_in_stock")
                vals["state"] = "done"
            return events, vals

        # price_drop
        if price is None or currency != self.currency_id:
            return events, vals
        cooldown_ok = not self.last_notified_date or (
            now - self.last_notified_date >= timedelta(hours=settings["cooldown_hours"])
        )
        reference = self.reference_price or self.subscription_price or price
        below_reference = currency.compare_amounts(price, reference) < 0
        if self.target_price:
            at_target = currency.compare_amounts(price, self.target_price) <= 0
            if not at_target:
                if self.target_reached:
                    vals["target_reached"] = False  # back above target: re-arm
                return events, vals
            if not self.target_reached:
                # first time at or under target (whatever the reference)
                if cooldown_ok or not self.last_notified_date:
                    events.append("target_reached")
                    vals.update(target_reached=True, target_reached_date=now,
                                reference_price=price, last_notified_price=price)
                return events, vals
            if below_reference and cooldown_ok and self._drop_is_significant(reference, price, settings):
                events.append("price_drop")
                vals.update(reference_price=price, last_notified_price=price)
            return events, vals

        if below_reference and cooldown_ok and self._drop_is_significant(reference, price, settings):
            events.append("price_drop")
            vals.update(reference_price=price, last_notified_price=price)
        return events, vals

    @staticmethod
    def _drop_is_significant(reference, price, settings):
        if not reference:
            return True
        return (reference - price) / reference * 100.0 >= (settings["min_drop_percent"] or 0.0) - 1e-9

    def _create_notifications(self, kind, snap, settings):
        """Create one notification per enabled channel. Duplicate-proof: a unique index on
        (alert, event, channel) rejects a second notification for the same event."""
        self.ensure_one()
        Notification = self.env["afkary.product.alert.notification"].sudo()
        event_no = self.event_count + 1
        super(ProductAlert, self).write({"event_count": event_no})
        old_price = self.reference_price if kind != "back_in_stock" else False
        base = {
            "alert_id": self.id,
            "kind": kind,
            "event_key": f"{kind}:{event_no}",
            "old_price": old_price,
            "new_price": snap["price"] or 0.0,
            "target_price": self.target_price,
            "currency_id": snap["currency"].id,
        }
        vals_list = []
        if settings["email_enabled"] and self.email:
            digest = (kind == "price_drop" and self.delivery_mode == "digest" and settings["digest_enabled"])
            vals_list.append({**base, "channel": "email", "state": "digest" if digest else "pending"})
        if (settings["whatsapp_enabled"] and self.whatsapp_consent and self.whatsapp_number
                and not (kind == "price_drop" and self.delivery_mode == "digest")):
            vals_list.append({**base, "channel": "whatsapp", "state": "pending"})
        if settings["website_enabled"] and self.partner_id and self.partner_id.sudo().user_ids:
            vals_list.append({**base, "channel": "website", "state": "sent",
                              "sent_date": fields.Datetime.now()})
        created = 0
        for vals in vals_list:
            try:
                with self.env.cr.savepoint():
                    Notification.create(vals)
                    created += 1
            except pg_errors.UniqueViolation:
                _logger.info("Product alert %s: notification %s/%s already exists", self.id,
                             vals["event_key"], vals["channel"])
        return created

    # ------------------------------------------------------------------
    # Subscribe API (used by controllers, portal and tests)
    # ------------------------------------------------------------------

    @api.model
    def _subscribe(self, website, product_tmpl, product=None, *, alert_type, partner=None, email=None,
                   target_price=None, delivery_mode="instant", whatsapp_number=None,
                   whatsapp_consent=False, pricelist=None, fiscal_position=None, lang=None,
                   source="backend", ip_hash=None, confirmed=True):
        """Create or update the subscription of a customer (or guest email) to a product.

        Existing subscriptions (even unsubscribed or completed ones) are reused, so a customer
        never has two of the same kind for one product.
        :return: the alert (sudo)
        """
        self = self.sudo()  # noqa: PLW0642
        if alert_type not in self._enabled_types():
            raise UserError(self.env._("These alerts are turned off."))
        partner = partner.sudo() if partner else self.env["res.partner"]
        email = (partner.email if partner else email) or email
        if not email_normalize(email or ""):
            raise UserError(self.env._("Please enter a valid email address."))
        if product and product.product_tmpl_id != product_tmpl:
            raise UserError(self.env._("This variant does not belong to the product."))
        number = normalize_whatsapp(whatsapp_number) if whatsapp_number else ""
        if whatsapp_number and not number:
            raise UserError(self.env._("Please enter a valid WhatsApp number with its country code."))
        if target_price is not None and target_price is not False:
            if target_price < 0:
                raise UserError(self.env._("The target price cannot be negative."))
        Pricing = self.env["afkary.product.alert.pricing"]
        if partner:
            # logged-in customers: their own pricelist first, like the shop
            pricelist = Pricing._pricelist_for_partner(website, partner, fallback=pricelist)
        elif pricelist is None:
            pricelist = Pricing._default_pricelist(website)
        fiscal_position = fiscal_position if fiscal_position is not None else (
            Pricing._fiscal_position_for_partner(website, partner or None)
        )
        record = product or product_tmpl
        snap = Pricing._get_snapshots(website, pricelist, fiscal_position, record)[record.id]
        if not snap["sellable"]:
            raise UserError(self.env._("This product is not available on our website."))
        if alert_type == "back_in_stock" and snap["available"]:
            raise UserError(self.env._("Good news: this product is available right now."))
        if alert_type == "price_drop" and target_price and snap["price"] is not None and \
                snap["currency"].compare_amounts(target_price, snap["price"]) >= 0:
            raise UserError(self.env._(
                "Your target price must be lower than the current price (%s).",
                self._format_amount(snap["price"], snap["currency"]),
            ))

        subscriber_key = f"p{partner.id}" if partner else "e:" + email_normalize(email)
        existing = self.with_context(active_test=False).search([
            ("website_id", "=", website.id),
            ("product_tmpl_id", "=", product_tmpl.id),
            ("product_id", "=", product.id if product else False),
            ("alert_type", "=", alert_type),
            ("subscriber_key", "=", subscriber_key),
        ], limit=1)
        settings = self._afk_settings()
        if not existing or existing.state == "cancelled":
            active_count = self.search_count([("subscriber_key", "=", subscriber_key),
                                              ("state", "in", ("pending", "active", "paused"))])
            if active_count >= settings["max_alerts_per_subscriber"]:
                raise UserError(self.env._(
                    "You already follow %s products. Remove some alerts in My Product Alerts first.",
                    active_count,
                ))
        state = "active" if confirmed else "pending"
        if existing and existing.state == "active" and not confirmed:
            state = "active"  # a confirmed guest keeps its confirmed subscription
        vals = {
            "state": state,
            "email": email,
            "delivery_mode": delivery_mode if delivery_mode in ("instant", "digest") else "instant",
            "target_price": target_price or False if alert_type == "price_drop" else False,
            "pricelist_id": pricelist.id,
            "fiscal_position_id": fiscal_position.id,
            "lang": lang or partner.lang or self.env.lang,
        }
        if number:
            vals.update(whatsapp_number=number, whatsapp_consent=bool(whatsapp_consent))
        elif whatsapp_consent is False and existing:
            vals.update(whatsapp_consent=False)
        if existing:
            if existing.state in ("cancelled", "done"):
                # starting again: new baseline
                vals.update(
                    subscription_price=snap["price"] or 0.0, reference_price=snap["price"] or 0.0,
                    current_price=snap["price"] or 0.0, is_available=snap["available"],
                    target_reached=False, last_notified_date=False,
                    confirmed_date=fields.Datetime.now() if confirmed else False,
                    unsubscribed_date=False, currency_id=snap["currency"].id,
                )
            existing.write(vals)
            return existing
        vals.update({
            "website_id": website.id,
            "product_tmpl_id": product_tmpl.id,
            "product_id": product.id if product else False,
            "alert_type": alert_type,
            "partner_id": partner.id or False,
            "currency_id": snap["currency"].id,
            "source": source,
            "ip_hash": ip_hash,
        })
        try:
            with self.env.cr.savepoint():
                return self.create(vals)
        except pg_errors.UniqueViolation:
            # concurrent double click: the other request created it
            return self.search([
                ("website_id", "=", website.id), ("product_tmpl_id", "=", product_tmpl.id),
                ("product_id", "=", product.id if product else False),
                ("alert_type", "=", alert_type), ("subscriber_key", "=", subscriber_key),
            ], limit=1)

    @api.model
    def _hash_ip(self, ip):
        if not ip:
            return False
        secret = self.env["ir.config_parameter"].sudo().get_str("database.secret")
        return hashlib.sha256(f"{secret}:{ip}".encode()).hexdigest()[:32]

    @api.model
    def _format_amount(self, amount, currency, lang=None):
        return format_amount(self.env, amount or 0.0, currency, lang_code=lang or self.env.lang)

    # ------------------------------------------------------------------
    # Customer actions
    # ------------------------------------------------------------------

    def action_confirm(self):
        self.filtered(lambda a: a.state == "pending").write({
            "state": "active", "confirmed_date": fields.Datetime.now(),
        })

    def action_pause(self):
        self.filtered(lambda a: a.state == "active").write({"state": "paused"})

    def action_activate(self):
        for alert in self.filtered(lambda a: a.state in ("paused", "done", "cancelled")):
            vals = {"state": "active", "unsubscribed_date": False}
            if alert.state in ("done", "cancelled"):
                snap = alert._snapshot()
                vals.update(is_available=snap["available"], target_reached=False,
                            reference_price=snap["price"] or alert.reference_price)
            alert.write(vals)

    def action_unsubscribe(self):
        self.filtered(lambda a: a.state != "cancelled").write({"state": "cancelled"})
        # pending notifications of an unsubscribed alert are never sent
        self.env["afkary.product.alert.notification"].sudo().search([
            ("alert_id", "in", self.ids), ("state", "in", ("pending", "digest")),
        ]).write({"state": "cancelled", "error_message": self.env._("Unsubscribed")})

    def action_check_now(self):
        settings = self._afk_settings()
        self.filtered(lambda a: a.state == "active")._evaluate(settings)
        self.env["afkary.product.alert.notification"]._trigger_send()

    def action_view_notifications(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "afkary_product_alerts.action_alert_notification")
        action.update(domain=[("alert_id", "=", self.id)], context={"search_default_group_kind": 0})
        return action

    # ------------------------------------------------------------------
    # Links
    # ------------------------------------------------------------------

    def _get_base_url(self):
        self.ensure_one()
        return self.website_id.get_base_url()

    def _product_url(self):
        self.ensure_one()
        url = (self.product_id or self.product_tmpl_id).sudo().website_url or self.product_tmpl_id.sudo().website_url
        return self._get_base_url() + url

    def _unsubscribe_url(self):
        self.ensure_one()
        return f"{self._get_base_url()}/product-alerts/unsubscribe/{self.sudo().access_token}"

    def _confirm_url(self):
        self.ensure_one()
        return f"{self._get_base_url()}/product-alerts/confirm/{self.sudo().access_token}"

    def _manage_url(self):
        self.ensure_one()
        if not self.is_guest:
            return f"{self._get_base_url()}/my/product-alerts"
        return f"{self._get_base_url()}/product-alerts/manage/{self._email_token(self.email)}"

    @api.model
    def _email_token(self, email):
        """Stateless token for 'manage / unsubscribe all' links of a guest email."""
        from odoo.tools.misc import hmac  # noqa: PLC0415
        normalized = email_normalize(email or "") or ""
        digest = hmac(self.env(su=True), "afkary-product-alerts-email", normalized)
        import base64  # noqa: PLC0415
        payload = base64.urlsafe_b64encode(normalized.encode()).decode().rstrip("=")
        return f"{payload}.{digest[:40]}"

    @api.model
    def _email_from_token(self, token):
        import base64  # noqa: PLC0415
        try:
            payload, _sig = token.split(".", 1)
            email = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode()
        except (ValueError, UnicodeDecodeError):
            return False
        expected = self._email_token(email)
        if not secrets.compare_digest(expected, token):
            return False
        return email

    # ------------------------------------------------------------------
    # Confirmation email for guests
    # ------------------------------------------------------------------

    def _send_confirmation(self):
        template = self.env.ref("afkary_product_alerts.mail_template_confirm", raise_if_not_found=False)
        if not template:
            return
        for alert in self.filtered(lambda a: a.state == "pending"):
            template.sudo().with_context(lang=alert.lang).send_mail(alert.id, force_send=False)
        self.env.ref("mail.ir_cron_mail_scheduler_action").sudo()._trigger()

    @api.model
    def _cron_cleanup(self):
        """Drop guest subscriptions never confirmed after 7 days; old history after 2 years."""
        limit = fields.Datetime.now() - timedelta(days=7)
        self.sudo().search([("state", "=", "pending"), ("create_date", "<", limit)]).unlink()
        self.env["afkary.product.price.history"].sudo()._cleanup()

    # ------------------------------------------------------------------
    # Partner merge: a customer who logs in sees the alerts made as a guest
    # ------------------------------------------------------------------

    @api.model
    def _claim_guest_alerts(self, partner):
        """Attach confirmed guest alerts with the partner's email to the partner."""
        email = email_normalize(partner.email or "")
        if not email:
            return
        guest = self.sudo().search([
            ("partner_id", "=", False), ("subscriber_key", "=", "e:" + email),
            ("state", "!=", "pending"),
        ])
        for alert in guest:
            duplicate = self.sudo().search_count([
                ("website_id", "=", alert.website_id.id), ("product_tmpl_id", "=", alert.product_tmpl_id.id),
                ("product_id", "=", alert.product_id.id), ("alert_type", "=", alert.alert_type),
                ("subscriber_key", "=", f"p{partner.id}"),
            ])
            if not duplicate:
                alert.write({"partner_id": partner.id})
                alert.notification_ids.write({"partner_id": partner.id})

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------

    @api.model
    def get_dashboard_data(self):
        if not self.env.user.has_group("afkary_product_alerts.group_alert_user"):
            raise UserError(self.env._("You are not allowed to see the product alerts dashboard."))
        Alert = self.sudo()
        Notif = self.env["afkary.product.alert.notification"].sudo()
        now = fields.Datetime.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        live = [("state", "in", ("active", "paused"))]
        by_type = dict(Alert._read_group(live, ["alert_type"], ["__count"]))
        sent_domain = [("state", "=", "sent"), ("channel", "!=", "website"), ("kind", "!=", "digest")]
        sent_by_kind = dict(Notif._read_group(sent_domain, ["kind"], ["__count"]))
        month_sent = Notif.search_count(sent_domain + [("sent_date", ">=", month_start)])
        clicks = Notif._read_group([("click_count", ">", 0)], [], ["click_count:sum"])[0][0] or 0
        orders = Notif._read_group([("order_id", "!=", False)], [], ["order_id:count_distinct"])[0][0]
        revenue = Notif.search([("order_id", "!=", False)]).order_id
        currency = self.env.company.currency_id
        revenue_total = sum(o.currency_id._convert(o.amount_total, currency, o.company_id, o.date_order or now)
                            for o in revenue)
        top = Alert._read_group(live, ["product_tmpl_id"], ["__count"], order="__count desc", limit=10)
        demand = Alert._read_group(
            live + [("alert_type", "=", "back_in_stock")], ["product_tmpl_id"], ["__count"],
            order="__count desc", limit=10)
        failed = Notif.search_count([("state", "=", "failed")])
        pending = Notif.search_count([("state", "in", ("pending", "queued", "digest"))])
        followers = len(Alert._read_group(live, ["subscriber_key"], []))
        return {
            "currency_id": currency.id,
            "kpis": [
                {"key": "subscriptions", "label": self.env._("Active subscriptions"),
                 "value": sum(by_type.values()), "icon": "notifications"},
                {"key": "followers", "label": self.env._("Customers following"), "value": followers,
                 "icon": "group"},
                {"key": "price_drop", "label": self.env._("Price drop alerts"),
                 "value": by_type.get("price_drop", 0), "icon": "south_east"},
                {"key": "back_in_stock", "label": self.env._("Back-in-stock alerts"),
                 "value": by_type.get("back_in_stock", 0), "icon": "inventory_2"},
                {"key": "month_sent", "label": self.env._("Notifications sent this month"),
                 "value": month_sent, "icon": "send"},
                {"key": "clicks", "label": self.env._("Clicks on alert links"), "value": clicks,
                 "icon": "mouse"},
                {"key": "orders", "label": self.env._("Orders after an alert"), "value": orders,
                 "icon": "shopping_bag", "amount": revenue_total},
                {"key": "failed", "label": self.env._("Failed notifications"), "value": failed,
                 "icon": "error", "warn": bool(failed)},
            ],
            "sent_by_kind": [
                {"label": label, "value": sent_by_kind.get(kind, 0)}
                for kind, label in Notif._fields["kind"]._description_selection(self.env)
                if kind != "digest"
            ],
            "pending": pending,
            "top_products": [{"id": t.id, "name": t.display_name, "count": c} for t, c in top],
            "top_demand": [{"id": t.id, "name": t.display_name, "count": c} for t, c in demand],
        }
