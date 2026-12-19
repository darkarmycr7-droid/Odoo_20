{
    "name": "Afkary AI Product Finder",
    "version": "20.0.1.1.0",
    "summary": "Shopping assistant that finds real products from a description in English or Arabic",
    "description": """
A floating assistant on every website page. Customers describe what they need
("a vase under 5 KWD", "gifts for Ramadan") and get matching products, can
refine, compare, and add to the cart in the same conversation.

* Every product, price, stock level and variant is read from Odoo, with the
  customer's own pricelist and the website's tax display. The AI only turns the
  message into a structured request: it never writes what the customer sees.
* Exact matches are kept apart from alternatives, which say what differs.
* Works without AI (built-in English and Arabic rules) when no provider is set,
  when the daily limit is reached, or when the provider does not answer.
* Providers are adapters (afkary.ai.provider); Claude (Anthropic) is included
  and needs the Python package "anthropic".
* Settings per website, and usage statistics in Website > Reporting.
* No page, cart or checkout view is changed.
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["afkary_smart_search", "website_sale", "website_sale_stock"],
    "data": [
        "security/ir.access.csv",
        "views/website_templates.xml",
        "views/website_views.xml",
        "views/res_config_settings_views.xml",
        "views/report_views.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_ai_product_finder/static/src/scss/ai_finder.scss",
            "afkary_ai_product_finder/static/src/interactions/ai_finder.js",
            "afkary_ai_product_finder/static/src/xml/ai_finder.xml",
        ],
    },
    "installable": True,
}
