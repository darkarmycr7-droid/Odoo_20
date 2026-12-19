{
    "name": "Afkary Website Support Popup",
    "version": "20.0.1.0.0",
    "summary": "Floating WhatsApp and call support popup on every website page",
    "description": """
Adds a floating button to every website page. It opens a small popup with two
ways to reach the support team: a WhatsApp chat and a phone call.

* Configured per website in Website > Configuration > Settings > Customer Support.
* Nothing shows until a WhatsApp or phone number is filled in.
* Stacks above the live chat button when both are in the same corner.
* Arabic (RTL) included. No page, header, footer or checkout view is changed.
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website"],
    "data": [
        "views/website_templates.xml",
        "views/website_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_website_support/static/src/scss/support_popup.scss",
            "afkary_website_support/static/src/interactions/support_popup.js",
        ],
    },
    "installable": True,
}
