{
    "name": "Afkary Visual Product Search",
    "version": "20.0.1.0.0",
    "summary": "Customers find products with a photo: upload or camera, real products, prices and stock",
    "description": """
A camera button in the website search bar opens "Find Products Using an Image".
Customers upload a photo or take one, and get the products of the shop that look
like it, with their real prices, stock and cart buttons.

* An image model (OpenAI CLIP, run locally with ONNX Runtime) compares the
  photo with the indexed images of the published products and says what it
  sees (kind of object, colour, material, shape). No AI service is needed and
  the photo never leaves the server, unless a cloud provider (Claude) is
  switched on for richer descriptions.
* Products are kept only when they look like the photo AND are the same kind of
  object: unrelated products are never shown to fill the page.
* "Find similar products" and "Find the exact product" modes; words can be
  added ("in black, under 3 KWD", "cheaper", "same brand") and results
  filtered by category, brand, colour, price, availability and attributes.
* Everything shown comes from Odoo at that moment: visibility, pricelist,
  currency, taxes, stock, variants. The photo is not stored.
* Background indexing follows product changes; settings, index status and
  analytics in the Website app.

Needs the Python packages numpy and onnxruntime, and the model files (see
docs/visual-search/README.md).
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["afkary_ai_product_finder", "afkary_smart_search", "website_sale", "website_sale_stock"],
    "external_dependencies": {"python": ["numpy", "onnxruntime"]},
    "data": [
        "security/ir.access.csv",
        "views/index_views.xml",
        "views/res_config_settings_views.xml",
        "views/report_views.xml",
        "views/website_templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_visual_product_search/static/src/scss/visual_search.scss",
            "afkary_visual_product_search/static/src/interactions/visual_search.js",
            "afkary_visual_product_search/static/src/xml/visual_search.xml",
        ],
    },
    "installable": True,
}
