from werkzeug.exceptions import NotFound

from odoo.http import request, route

from odoo.addons.portal.controllers.portal import CustomerPortal

from .main import ProductAlertController

FILTERS = {
    "all": ("All Alerts", []),
    "price_drop": ("Price Drop Alerts", [("alert_type", "=", "price_drop")]),
    "back_in_stock": ("Back-in-Stock Alerts", [("alert_type", "=", "back_in_stock")]),
    "target_reached": ("Target Price Reached", [("target_reached", "=", True)]),
    "active": ("Active Alerts", [("state", "=", "active")]),
}


class ProductAlertPortal(CustomerPortal):

    def _prepare_portal_counter_values(self, counter):
        if counter == "afk_product_alert_count":
            partner = request.env.user.partner_id
            return "afkary.product.alert", [
                ("partner_id", "=", partner.id), ("state", "in", ("active", "paused", "done")),
            ], "read"
        return super()._prepare_portal_counter_values(counter)

    def _afk_alerts_domain(self):
        partner = request.env.user.partner_id
        return [("partner_id", "=", partner.id), ("website_id", "=", request.env.website.id),
                ("state", "in", ("active", "paused", "done"))]

    @route(["/my/product-alerts"], type="http", auth="user", website=True, sitemap=False)
    def my_product_alerts(self, filter="all", **kw):  # noqa: A002
        notice = request.session.pop("afk_pa_notice", None)
        Alert = request.env["afkary.product.alert"]
        Alert.sudo()._claim_guest_alerts(request.env.user.partner_id)
        if filter not in FILTERS:
            filter = "all"  # noqa: A001
        base_domain = self._afk_alerts_domain()
        # the access rule restricts customers to their own alerts; no sudo here
        alerts = Alert.search(base_domain + FILTERS[filter][1], order="state, create_date desc")
        counts = {key: Alert.search_count(base_domain + dom) for key, (_label, dom) in FILTERS.items()}
        Notification = request.env["afkary.product.alert.notification"]
        partner = request.env.user.partner_id
        recent = Notification.search([("partner_id", "=", partner.id), ("channel", "=", "website"),
                                      ("state", "=", "sent")], limit=10)
        unread = recent.filtered(lambda n: not n.is_read)
        values = self._prepare_portal_layout_values()
        values.update({
            "page_name": "product_alerts",
            "alerts": alerts,
            "afk_filters": [(key, request.env._(label), counts[key]) for key, (label, _d) in FILTERS.items()],
            "afk_filter": filter,
            "recent_notifications": recent,
            "unread_ids": set(unread.ids),
            "notice": notice,
            "snapshots": self._afk_live_snapshots(alerts),
        })
        response = request.render("afkary_product_alerts.portal_my_product_alerts", values)
        if unread:
            unread.sudo().write({"is_read": True})
        return response

    def _afk_live_snapshots(self, alerts):
        """Current price and availability with the customer's own pricelist."""
        Pricing = request.env["afkary.product.alert.pricing"]
        res = {}
        website = request.env.website
        variants = alerts.product_id
        templates = alerts.filtered(lambda a: not a.product_id).product_tmpl_id
        for records in (variants, templates):
            if records:
                for rec_id, snap in Pricing._get_snapshots(
                    website, request.pricelist, request.fiscal_position, records.sudo()
                ).items():
                    res[(records._name, rec_id)] = snap
        return {a.id: res.get(((a.product_id or a.product_tmpl_id)._name, (a.product_id or a.product_tmpl_id).id))
                for a in alerts}

    @route(["/my/product-alerts/<int:alert_id>"], type="http", auth="user", website=True,
           sitemap=False, methods=["POST"])
    def my_product_alert_action(self, alert_id, action=None, target_price=None, filter="all", **kw):  # noqa: A002
        alert = request.env["afkary.product.alert"].search(
            [("id", "=", alert_id)] + self._afk_alerts_domain(), limit=1)
        if not alert:
            raise NotFound()
        notice = ProductAlertController()._apply_action(alert.sudo(), action, target_price)
        if notice:
            request.session["afk_pa_notice"] = notice
        return request.redirect(f"/my/product-alerts?filter={filter if filter in FILTERS else 'all'}")
