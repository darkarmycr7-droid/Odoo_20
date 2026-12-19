"""WhatsApp Business Platform (Cloud API, Meta) adapter.

Only the official API is used: approved *template* messages sent with the
business phone number ID and a permanent access token from Meta Business
Manager. Nothing is sent unless WhatsApp is enabled in the settings, the
credentials are filled in, and the customer ticked the WhatsApp consent box.

Templates to create and get approved in Meta (category Marketing or Utility),
in English (`en`) and Arabic (`ar`), with these body variables:

* price drop      {{1}} customer, {{2}} product, {{3}} previous price, {{4}} new price
* target reached  {{1}} customer, {{2}} product, {{3}} target price,   {{4}} current price
* back in stock   {{1}} customer, {{2}} product, {{3}} current price

and one dynamic URL button "Shop now" whose URL is
`https://<your website>/product-alerts/go/{{1}}` (the module fills {{1}}).
Optionally an image header (setting "Templates have an image header").
"""

import logging

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

PARAM = "afkary_product_alerts."
GRAPH_URL = "https://graph.facebook.com/{version}/{phone_id}/messages"
TIMEOUT = 15
# Cloud API error codes worth retrying (rate limits, temporary errors)
TEMPORARY_CODES = {1, 2, 4, 17, 80007, 130429, 131000, 131016, 131048, 131056, 133004}


class ProductAlertWhatsapp(models.AbstractModel):
    _name = "afkary.product.alert.whatsapp"
    _description = "Product Alerts: WhatsApp Cloud API"

    @api.model
    def _config(self):
        ICP = self.env["ir.config_parameter"].sudo()
        return {
            "version": ICP.get_str(PARAM + "whatsapp_api_version", "v21.0") or "v21.0",
            "phone_id": ICP.get_str(PARAM + "whatsapp_phone_number_id", ""),
            "token": ICP.get_str(PARAM + "whatsapp_token", ""),
            "header_image": ICP.get_bool(PARAM + "whatsapp_header_image", False),
            "templates": {
                "price_drop": ICP.get_str(PARAM + "whatsapp_template_price_drop", "afkary_price_drop"),
                "target_reached": ICP.get_str(PARAM + "whatsapp_template_target_reached", "afkary_target_price"),
                "back_in_stock": ICP.get_str(PARAM + "whatsapp_template_back_in_stock", "afkary_back_in_stock"),
            },
        }

    @api.model
    def _is_configured(self):
        config = self._config()
        return bool(config["phone_id"] and config["token"])

    @api.model
    def _build_payload(self, notification, config):
        notif = notification.with_context(lang=notification.lang)
        product = notif._product()
        name = notif._customer_name() or notif.env._("customer")
        if notif.kind == "price_drop":
            body = [name, product.display_name, notif._amount("old_price"), notif._amount("new_price")]
        elif notif.kind == "target_reached":
            body = [name, product.display_name, notif._amount("target_price"), notif._amount("new_price")]
        else:
            body = [name, product.display_name, notif._amount("new_price")]
        components = []
        if config["header_image"]:
            components.append({"type": "header", "parameters": [
                {"type": "image", "image": {"link": notif._image_url()}}]})
        components.append({"type": "body", "parameters": [{"type": "text", "text": str(v)} for v in body]})
        components.append({"type": "button", "sub_type": "url", "index": "0",
                           "parameters": [{"type": "text", "text": notif.access_token}]})
        return {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": notif.whatsapp_number,
            "type": "template",
            "template": {
                "name": config["templates"][notif.kind],
                "language": {"code": "ar" if (notif.lang or "").startswith("ar") else "en"},
                "components": components,
            },
        }

    @api.model
    def _send_notification(self, notification):
        """Send one notification.

        :return: (ok, provider message id, error text, temporary error?)
        """
        config = self._config()
        if not (config["phone_id"] and config["token"]):
            return False, False, self.env._("WhatsApp is not configured (phone number ID / access token)."), True
        if not notification.whatsapp_number:
            return False, False, self.env._("No WhatsApp number."), False
        payload = self._build_payload(notification, config)
        url = GRAPH_URL.format(version=config["version"], phone_id=config["phone_id"])
        try:
            response = requests.post(
                url, json=payload, timeout=TIMEOUT,
                headers={"Authorization": f"Bearer {config['token']}"},
            )
        except requests.RequestException as e:
            return False, False, f"WhatsApp: {e.__class__.__name__}", True
        try:
            data = response.json()
        except ValueError:
            data = {}
        if response.ok and data.get("messages"):
            return True, data["messages"][0].get("id"), False, False
        error = data.get("error") or {}
        code = error.get("code")
        message = f"WhatsApp {response.status_code}: {error.get('message') or response.reason}"
        temporary = response.status_code in (429, 500, 502, 503, 504) or code in TEMPORARY_CODES
        _logger.warning("Product alert WhatsApp notification %s failed: %s", notification.id, message)
        return False, False, message, temporary
