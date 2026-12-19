{
    "name": "Afkary Website Arabic",
    "version": "20.0.1.0.0",
    "summary": "Arabic for storefront phrases still untranslated in Odoo 20",
    "description": """
Odoo 20's own Arabic translation file leaves some new storefront phrases
empty (wishlist, product specifications, cart, order confirmation, customer
account and order pages, password-reset email). This module only ships i18n/ar.po with those
phrases, so Arabic pages read fully in Arabic. Phrases are matched to Odoo's
templates by their external ids; once Odoo fills them upstream, this module
can be uninstalled.

Load or refresh after changing ar.po:
    odoo-bin -d <db> -u afkary_website_arabic --i18n-overwrite
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website_sale", "website_sale_stock", "sale", "portal", "payment", "auth_signup"],
    "data": [],
    "installable": True,
}
