{
    "name": "Afkary Smart Product Alerts",
    "version": "20.0.1.0.0",
    "summary": "Price drop, target price and back-in-stock alerts with price history",
    "description": """
Customers follow products and are told when it matters:

* Price drop alerts, with an optional target price.
* Back-in-stock alerts, per product or per variant.
* Email (branded, Arabic included), website bell with unread count, optional
  WhatsApp through the official WhatsApp Business Cloud API.
* Weekly deal digest for customers who prefer one email a week.
* Price history chart on the product page.
* "My Product Alerts" in My Account.
* Backend: subscriptions, notification history (sent / failed / pending),
  analytics, settings.

Prices are the real website prices: the customer's pricelist, the website
currency, taxes as displayed, and the variant. Availability follows the
website rules: published, saleable, the website's warehouse and the
"continue selling" option.
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website_sale", "website_sale_stock", "sale_stock", "portal", "mail"],
    "data": [
        "security/groups.xml",
        "security/ir.access.csv",
        "data/ir_cron.xml",
        "data/mail_layout.xml",
        "data/mail_templates.xml",
        "data/portal_entry.xml",
        "views/product_alert_views.xml",
        "views/notification_views.xml",
        "views/price_history_views.xml",
        "views/report_views.xml",
        "views/product_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
        "views/website_templates.xml",
        "views/portal_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_product_alerts/static/src/scss/product_alerts.scss",
            "afkary_product_alerts/static/src/interactions/alert_popup.js",
            "afkary_product_alerts/static/src/interactions/price_history.js",
            "afkary_product_alerts/static/src/interactions/my_alerts.js",
        ],
        "web.assets_backend": [
            "afkary_product_alerts/static/src/backend/**/*",
        ],
    },
    "post_init_hook": "_post_init_hook",
    "installable": True,
}
