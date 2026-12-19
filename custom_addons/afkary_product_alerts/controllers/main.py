import logging
from datetime import timedelta

from werkzeug.exceptions import NotFound

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.http import Controller, request, route
from odoo.tools import email_normalize

_logger = logging.getLogger(__name__)

SESSION_KEY = "afk_pa_subscribed"
SESSION_RATE_KEY = "afk_pa_rate"


class ProductAlertController(Controller):

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _settings(self):
        return request.env["afkary.product.alert"].sudo()._afk_settings()

    def _is_public(self):
        return request.env.user._is_public()

    def _resolve_product(self, product_template_id, product_id=None):
        """Published product (and variant) of the current website, or 404."""
        website = request.env.website
        Template = request.env["product.template"].sudo().with_context(website_id=website.id)
        template = Template.browse(int(product_template_id or 0)).exists()
        variant = request.env["product.product"].sudo().browse(int(product_id or 0)).exists()
        if variant and not template:
            template = variant.product_tmpl_id.with_context(website_id=website.id)
        if not template or not template.website_published or not template.sale_ok:
            raise NotFound()
        if variant and variant.product_tmpl_id != template:
            raise NotFound()
        if not variant and len(template.product_variant_ids) == 1:
            variant = template.product_variant_ids
        return template, variant

    def _snapshot(self, template, variant):
        record = variant or template
        Pricing = request.env["afkary.product.alert.pricing"]
        return Pricing._get_snapshots(
            request.env.website, request.pricelist, request.fiscal_position, record
        )[record.id]

    def _subscriber_domain(self):
        if self._is_public():
            return None
        return [("subscriber_key", "=", f"p{request.env.user.partner_id.id}")]

    def _mask_email(self, email):
        if not email or "@" not in email:
            return ""
        name, domain = email.split("@", 1)
        return f"{name[:2]}{'•' * max(len(name) - 2, 1)}@{domain}"

    def _ip_hash(self):
        return request.env["afkary.product.alert"].sudo()._hash_ip(request.httprequest.remote_addr)

    def _check_rate_limit(self, settings):
        """Per visitor (IP) and per session: at most N subscriptions an hour."""
        limit = settings["rate_limit_per_hour"]
        if not limit:
            return
        since = fields.Datetime.now() - timedelta(hours=1)
        ip_hash = self._ip_hash()
        recent = request.env["afkary.product.alert"].sudo().search_count([
            ("ip_hash", "=", ip_hash), ("create_date", ">=", since)])
        session_hits = [t for t in request.session.get(SESSION_RATE_KEY, [])
                        if t > (fields.Datetime.now() - timedelta(hours=1)).timestamp()]
        if recent >= limit or len(session_hits) >= limit:
            raise UserError(request.env._("Too many requests. Please try again in a little while."))
        session_hits.append(fields.Datetime.now().timestamp())
        request.session[SESSION_RATE_KEY] = session_hits

    # ------------------------------------------------------------------
    # Popup data
    # ------------------------------------------------------------------

    @route("/product-alerts/info", type="jsonrpc", auth="public", website=True, sitemap=False, readonly=True)
    def info(self, product_template_id, product_id=None, **kw):
        settings = self._settings()
        template, variant = self._resolve_product(product_template_id, product_id)
        snap = self._snapshot(template, variant)
        record = variant or template
        currency = snap["currency"]
        Alert = request.env["afkary.product.alert"].sudo()
        existing = {}
        domain = self._subscriber_domain()
        if domain is not None:
            alerts = Alert.search(domain + [
                ("website_id", "=", request.env.website.id), ("product_tmpl_id", "=", template.id),
                ("product_id", "=", variant.id if variant else False),
                ("state", "in", ("pending", "active", "paused")),
            ])
            for alert in alerts:
                existing[alert.alert_type] = {
                    "id": alert.id, "state": alert.state, "target_price": alert.target_price or None,
                    "delivery_mode": alert.delivery_mode,
                }
        else:
            for key in request.session.get(SESSION_KEY, []):
                tmpl_id, var_id, alert_type = key.split(":")
                if int(tmpl_id) == template.id and int(var_id or 0) == (variant.id or 0):
                    existing[alert_type] = {"state": "session"}
        user = request.env.user
        image_holder = record if record._name == "product.product" and record.image_variant_128 else template
        return {
            "name": record.with_context(display_default_code=False).display_name,
            "variant_label": variant.product_template_attribute_value_ids._get_combination_name() if variant else "",
            "any_variant": not variant and len(template.product_variant_ids) > 1,
            "image_url": f"/web/image/{image_holder._name}/{image_holder.id}/image_256",
            "price": snap["price"],
            "price_formatted": Alert._format_amount(snap["price"], currency) if snap["price"] is not None else "",
            "currency": {"symbol": currency.symbol, "position": currency.position,
                         "digits": currency.decimal_places},
            "sellable": snap["sellable"],
            "available": snap["available"],
            "types": {"price_drop": settings["price_drop_enabled"],
                      "back_in_stock": settings["back_in_stock_enabled"]},
            "digest": settings["digest_enabled"] and settings["email_enabled"],
            "whatsapp": settings["whatsapp_enabled"],
            "logged_in": not user._is_public(),
            "email_masked": self._mask_email(user.partner_id.email) if not user._is_public() else "",
            "whatsapp_number": "",
            "existing": existing,
        }

    # ------------------------------------------------------------------
    # Subscribe
    # ------------------------------------------------------------------

    @route("/product-alerts/subscribe", type="jsonrpc", auth="public", website=True, sitemap=False, methods=["POST"])
    def subscribe(self, product_template_id, product_id=None, price_drop=False, back_in_stock=False,
                  target_price=None, digest=False, email=None, whatsapp_number=None, whatsapp_consent=False,
                  website_hp=None, source="product_page", **kw):
        settings = self._settings()
        if website_hp:  # honeypot filled by a bot: pretend success, store nothing
            return {"ok": True, "messages": [], "needs_confirmation": False}
        template, variant = self._resolve_product(product_template_id, product_id)
        if not (price_drop or back_in_stock):
            return {"ok": False, "error": request.env._("Choose at least one alert.")}
        is_public = self._is_public()
        partner = None if is_public else request.env.user.partner_id
        if is_public:
            email = (email or "").strip()
            if not email_normalize(email):
                return {"ok": False, "error": request.env._("Please enter a valid email address."), "field": "email"}
        elif not partner.email:
            if not email_normalize(email or ""):
                return {"ok": False, "error": request.env._("Please enter a valid email address."), "field": "email"}
            partner.sudo().email = email.strip()
        if whatsapp_number and not settings["whatsapp_enabled"]:
            whatsapp_number = None
        if whatsapp_number and not whatsapp_consent:
            return {"ok": False, "field": "whatsapp",
                    "error": request.env._("Please tick the box to agree to receive alerts on WhatsApp.")}
        try:
            target = float(target_price) if target_price not in (None, "", False) else None
        except (TypeError, ValueError):
            return {"ok": False, "field": "target", "error": request.env._("Please enter a valid target price.")}
        try:
            self._check_rate_limit(settings)
        except UserError as e:
            return {"ok": False, "error": str(e.args[0])}

        confirmed = not (is_public and settings["guest_confirmation"])
        Alert = request.env["afkary.product.alert"].sudo()
        common = dict(
            partner=partner, email=email, whatsapp_number=whatsapp_number,
            whatsapp_consent=bool(whatsapp_consent and whatsapp_number),
            pricelist=request.pricelist, fiscal_position=request.fiscal_position,
            lang=request.env.lang, source=source if source in ("product_page", "product_card") else "product_page",
            ip_hash=self._ip_hash(), confirmed=confirmed,
        )
        messages, alerts = [], Alert
        snap = self._snapshot(template, variant)
        try:
            # all or nothing: a refused second alert must not leave the first one behind
            with request.env.cr.savepoint():
                if price_drop:
                    alerts |= Alert._subscribe(
                        request.env.website, template, variant or None, alert_type="price_drop",
                        target_price=target, delivery_mode="digest" if digest else "instant", **common)
                    if target:
                        messages.append(request.env._(
                            "Your target price is %(target)s. We'll notify you when this product reaches your preferred price.",
                            target=Alert._format_amount(target, snap["currency"])))
                    elif digest:
                        messages.append(request.env._("Price drops will be in your weekly deals email."))
                    else:
                        messages.append(request.env._("We'll notify you as soon as the price drops."))
                if back_in_stock:
                    alerts |= Alert._subscribe(
                        request.env.website, template, variant or None, alert_type="back_in_stock", **common)
                    messages.append(request.env._("We'll notify you as soon as it is back in stock."))
        except (UserError, ValidationError) as e:
            request.env.invalidate_all()
            return {"ok": False, "error": str(e.args[0])}

        needs_confirmation = any(a.state == "pending" for a in alerts)
        if needs_confirmation:
            alerts.filtered(lambda a: a.state == "pending")._send_confirmation()
        if is_public:
            keys = set(request.session.get(SESSION_KEY, []))
            for alert in alerts:
                keys.add(f"{template.id}:{variant.id if variant else 0}:{alert.alert_type}")
            request.session[SESSION_KEY] = sorted(keys)[-200:]
        return {
            "ok": True,
            "messages": messages,
            "needs_confirmation": needs_confirmation,
            "manage_url": "/my/product-alerts" if not is_public else False,
        }

    @route("/product-alerts/stop", type="jsonrpc", auth="user", website=True, sitemap=False, methods=["POST"])
    def stop(self, alert_id, **kw):
        alert = request.env["afkary.product.alert"].browse(int(alert_id)).exists()
        # record rule: customers only reach their own alerts
        if not alert or alert.partner_id != request.env.user.partner_id:
            raise NotFound()
        alert.sudo().action_unsubscribe()
        return {"ok": True}

    # ------------------------------------------------------------------
    # Price history
    # ------------------------------------------------------------------

    @route("/product-alerts/price-history", type="jsonrpc", auth="public", website=True, sitemap=False, readonly=True)
    def price_history(self, product_template_id, product_id=None, **kw):
        settings = self._settings()
        if not settings["show_price_history"]:
            return {"points": []}
        template, variant = self._resolve_product(product_template_id, product_id)
        if not variant:
            variant = request.env["product.product"].sudo().browse(template._get_first_possible_variant_id())
        website = request.env.website
        History = request.env["afkary.product.price.history"].sudo()
        points = History._chart_data(website, variant, days=settings["history_days"])
        Pricing = request.env["afkary.product.alert.pricing"]
        public_pricelist = Pricing._default_pricelist(website)
        snap = Pricing._get_snapshots(website, public_pricelist, Pricing._fiscal_position_for_partner(website, None),
                                      variant)[variant.id]
        today = fields.Date.to_string(fields.Date.context_today(History))
        if snap["price"] is not None and (not points or points[-1]["date"] != today):
            points.append({"date": today, "price": snap["price"]})
        elif snap["price"] is not None:
            points[-1]["price"] = snap["price"]
        currency = snap["currency"]
        Alert = request.env["afkary.product.alert"].sudo()
        prices = [p["price"] for p in points]
        return {
            "points": points,
            "currency": {"symbol": currency.symbol, "position": currency.position, "digits": currency.decimal_places},
            "lowest": Alert._format_amount(min(prices), currency) if prices else "",
            "highest": Alert._format_amount(max(prices), currency) if prices else "",
            "current": Alert._format_amount(snap["price"], currency) if snap["price"] is not None else "",
            "is_lowest": bool(prices) and snap["price"] is not None and len(set(prices)) > 1
                         and currency.compare_amounts(snap["price"], min(prices)) <= 0,
            "days": settings["history_days"],
        }

    # ------------------------------------------------------------------
    # Links from emails
    # ------------------------------------------------------------------

    def _alert_by_token(self, token):
        if not token or len(token) < 20:
            raise NotFound()
        alert = request.env["afkary.product.alert"].sudo().search([("access_token", "=", token)], limit=1)
        if not alert:
            raise NotFound()
        return alert

    @route("/product-alerts/confirm/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def confirm(self, token, **kw):
        alert = self._alert_by_token(token)
        if alert.state == "pending":
            alert.action_confirm()
        return request.render("afkary_product_alerts.page_message", {
            "title": request.env._("Your alert is active"),
            "message": request.env._("Thank you! We'll let you know as soon as there is news about %s.",
                                     (alert.product_id or alert.product_tmpl_id).with_context(display_default_code=False).display_name),
            "alert": alert,
            "manage_url": alert._manage_url(),
        })

    @route("/product-alerts/unsubscribe/<string:token>", type="http", auth="public", website=True,
           sitemap=False, methods=["GET", "POST"])
    def unsubscribe(self, token, **kw):
        alert = self._alert_by_token(token)
        product_name = (alert.product_id or alert.product_tmpl_id).with_context(display_default_code=False).display_name
        if request.httprequest.method == "POST":
            # one-click unsubscribe (RFC 8058) and the confirmation button both POST here
            alert.action_unsubscribe()
            return request.render("afkary_product_alerts.page_message", {
                "title": request.env._("You are unsubscribed"),
                "message": request.env._("You will not receive more alerts for %s.", product_name),
                "alert": alert,
                "manage_url": alert._manage_url(),
            })
        return request.render("afkary_product_alerts.page_unsubscribe", {
            "alert": alert, "product_name": product_name, "token": token,
        })

    @route("/product-alerts/go/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def go(self, token, **kw):
        if not token or len(token) < 20:
            raise NotFound()
        notif = request.env["afkary.product.alert.notification"].sudo().search(
            [("access_token", "=", token)], limit=1)
        if not notif:
            raise NotFound()
        if not request.env["ir.http"].is_a_bot():
            notif._register_click()
            request.session["afk_pa_last_click"] = notif.id
        product = notif._product()
        url = product.website_url or notif.product_tmpl_id.sudo().website_url or "/shop"
        return request.redirect(url, local=True)

    # ------------------------------------------------------------------
    # Guest management page (link in every guest email)
    # ------------------------------------------------------------------

    @route("/product-alerts/manage/<string:token>", type="http", auth="public", website=True,
           sitemap=False, methods=["GET", "POST"])
    def manage(self, token, alert_id=None, action=None, target_price=None, **kw):
        Alert = request.env["afkary.product.alert"].sudo()
        email = Alert._email_from_token(token)
        if not email:
            raise NotFound()
        key = "e:" + email_normalize(email)
        alerts = Alert.search([("subscriber_key", "=", key), ("website_id", "=", request.env.website.id),
                               ("state", "!=", "cancelled")])
        notice = False
        if request.httprequest.method == "POST":
            if action == "unsubscribe_all":
                alerts.action_unsubscribe()
                notice = request.env._("All your product alerts are stopped.")
            elif alert_id:
                alert = alerts.filtered(lambda a: a.id == int(alert_id))
                if alert:
                    notice = self._apply_action(alert, action, target_price)
            alerts = alerts.exists().filtered(lambda a: a.state != "cancelled")
        return request.render("afkary_product_alerts.page_guest_manage", {
            "alerts": alerts, "email": email, "token": token, "notice": notice,
            "page_name": "product_alerts",
        })

    def _apply_action(self, alert, action, target_price=None):
        """Customer action on one alert. Return a notice text."""
        env = request.env
        if action == "pause":
            alert.action_pause()
            return env._("Alert paused.")
        if action == "resume":
            alert.action_activate()
            return env._("Alert active again.")
        if action == "remove":
            alert.action_unsubscribe()
            return env._("Alert removed.")
        if action == "target" and alert.alert_type == "price_drop":
            try:
                value = float(target_price) if target_price not in (None, "") else 0.0
            except ValueError:
                return env._("Please enter a valid target price.")
            if value < 0:
                return env._("Please enter a valid target price.")
            if value and alert.current_price and alert.currency_id.compare_amounts(value, alert.current_price) >= 0:
                return env._("Your target price must be lower than the current price (%s).",
                             alert._format_amount(alert.current_price, alert.currency_id))
            alert.write({"target_price": value or False})
            if value:
                return env._("Your target price is %(target)s. We'll notify you when this product reaches your preferred price.",
                             target=alert._format_amount(value, alert.currency_id))
            return env._("Target price removed: you will be told about any price drop.")
        if action == "mode" and alert.alert_type == "price_drop":
            alert.delivery_mode = "digest" if alert.delivery_mode == "instant" else "instant"
            return env._("Weekly digest turned on.") if alert.delivery_mode == "digest" else env._("Instant alerts turned on.")
        return False
