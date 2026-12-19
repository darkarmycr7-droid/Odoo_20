{
    "name": "Afkary Website Theme",
    "version": "20.0.1.1.0",
    "summary": "Arabic typography and cross-browser fixes for the Afkary website",
    "description": """
Small companion to the theme settings made in the website editor.
Odoo applies one font family to all languages; this module switches pages
shown in Arabic to IBM Plex Sans Arabic (self-hosted) and removes
letter-spacing and uppercase transforms, which break Arabic script.
It also gives the "Products" grid block a column layout that works in all
browsers (Odoo's own rule needs a CSS feature only recent Chrome supports).
Colours, English fonts, buttons, header and footer stay editable in
Website > Edit > Theme.
""",
    "category": "Website/Theme",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website"],
    "assets": {
        "web.assets_frontend": [
            "afkary_website_theme/static/src/scss/arabic_typography.scss",
            "afkary_website_theme/static/src/scss/product_grid_fallback.scss",
        ],
    },
    "installable": True,
}
