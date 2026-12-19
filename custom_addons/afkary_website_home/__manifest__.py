{
    "name": "Afkary Website Home",
    "version": "20.0.1.0.0",
    "summary": "Afkary storefront look: header, homepage sections, product cards and footer",
    "description": """
Implements the approved Afkary homepage mockups (desktop and mobile):

* Header: brown top bar (location, delivery messages, language links),
  logo + rounded search + Sign In / Wishlist / Cart with labels,
  an "All Categories" dropdown before the main menu.
  Mobile: menu button, centred logo, wishlist and cart, full-width search.
* Styles for the homepage sections (classes ``afk_*``): hero, trust strip,
  category tiles, collection banners, product cards, rooms, newsletter, footer.
* Photos taken from the mockups in ``static/img`` (replace them with real
  photos in Website > Edit at any time).

The page content itself stays editable in the website editor; it is written
by ``scripts/afkary_website_phase6_home.py``.
""",
    "category": "Website/Theme",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website_sale", "afkary_website_theme"],
    "data": [
        "views/header.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_website_home/static/src/scss/afkary_home.scss",
        ],
    },
    "installable": True,
}
