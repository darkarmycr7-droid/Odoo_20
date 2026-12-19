{
    "name": "Afkary Smart Search",
    "version": "20.0.1.1.0",
    "summary": "Bilingual (English/Arabic) product search with synonyms, relevance, "
    "recent and popular searches, and search analytics",
    "description": """
Adds to Odoo's native website search only what it does not already do:

* Cross-language matching: a product or category is found by its English or
  Arabic name whatever the language of the site.
* Arabic spelling variants (أ/إ/آ/ا, ة/ه, ى/ي, ؤ, ئ, tashkeel, tatweel,
  Arabic digits, the article "ال") and Latin accents are ignored.
* Synonym groups managed in Website > Configuration > Search > Synonyms.
* Relevance ranking (exact code, name start, word start, contains) with units
  sold in the last 90 days as tie-breaker, in the header suggestions and on
  /shop when no sort order is chosen.
* Empty-focus panel: recent searches (stored in the browser), popular search
  links, trending searches and top categories; a clear (×) button.
* Old (crossed-out) price and an "Out of stock" label in suggestions.
* Search analytics in Website > Reporting > Searches (no customer data).
* Popular searches and categories on the /shop "no results" page.

Live suggestions, typo tolerance, filters, sorting and pagination stay Odoo's.
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    "depends": ["website_sale", "website_sale_stock"],
    "data": [
        "security/ir.access.csv",
        "data/search_data.xml",
        "views/backend_views.xml",
        "views/templates.xml",
    ],
    "assets": {
        "web.assets_frontend": [
            "afkary_smart_search/static/src/scss/smart_search.scss",
            "afkary_smart_search/static/src/interactions/smart_search.js",
            "afkary_smart_search/static/src/xml/smart_search.xml",
        ],
    },
    "post_init_hook": "_post_init_hook",
    "installable": True,
}
