{
    "name": "Afkary Website Carousel",
    "version": "20.0.1.2.0",
    "summary": "Draggable, swipeable card rows (Shop by Category, New Arrivals, Shop by Room)",
    "description": """
Turns any row of cards into a horizontal carousel: mouse drag, native touch and
trackpad scrolling, discreet arrows, keyboard and Arabic (RTL) support.

* Reusable: add the class ``afk_carousel`` to the element that directly contains
  the cards. The card design is never touched.
* For Odoo's "Products" grid block: add ``afk_products_carousel`` to the block.
* Installing turns on the homepage "Shop by Category", "New Arrivals" and
  "Shop by Room" rows;
  uninstalling puts them back.
""",
    "category": "Website/Theme",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["afkary_website_home"],
    "assets": {
        "web.assets_frontend": [
            "afkary_website_carousel/static/src/scss/carousel.scss",
            "afkary_website_carousel/static/src/scss/shop_by_category.scss",
            "afkary_website_carousel/static/src/scss/shop_by_room.scss",
            "afkary_website_carousel/static/src/scss/products.scss",
            "afkary_website_carousel/static/src/interactions/carousel.js",
            "afkary_website_carousel/static/src/xml/carousel.xml",
        ],
        "website.website_builder_assets": [
            "afkary_website_carousel/static/src/builder/carousel_cards_plugin.js",
            "afkary_website_carousel/static/src/builder/carousel_cards_option.xml",
        ],
    },
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
    "installable": True,
}
