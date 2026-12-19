import re

from odoo.fields import Domain
from odoo.http import request, route

from odoo.addons.website.controllers.main import Website
from odoo.addons.website_sale.controllers.main import WebsiteSale

from ..models.product_template import afk_key_domain

MAX_QUERY_LENGTH = 80
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_BOT_MARKERS = ("bot", "crawler", "spider", "slurp", "headless")


def clean_query(term):
    """Trim, drop control characters, collapse spaces and cap the length."""
    if not term or not isinstance(term, str):
        return ""
    term = _CONTROL_CHARS.sub(" ", term)
    return " ".join(term.split())[:MAX_QUERY_LENGTH]


class AfkarySmartSearchWebsite(Website):

    @route()
    def autocomplete(self, search_type=None, term=None, order=None, offset=0, limit=6,
                     max_nb_chars=999, options=None):
        term = clean_query(term)
        # Rank header suggestions by relevance (product.template._search_fetch).
        request.update_context(afk_relevance=True)
        return super().autocomplete(
            search_type, term, order, offset, limit, max_nb_chars, options
        )

    @route("/afkary/search/panel", type="jsonrpc", auth="public", website=True, readonly=True)
    def afkary_search_panel(self):
        """Content of the dropdown shown when the empty search box gets focus."""
        website = request.env.website
        lang = request.env.lang
        categories = website._afk_search_categories()
        url_for = request.env["ir.http"]._url_for
        return {
            "popular": [
                {"label": link["label"], "url": url_for(link["url"])}
                for link in request.env["afkary.search.popular"]._get_for_website(website)
            ],
            "trending": request.env["afkary.search.log"]._get_trending(website, lang),
            "categories": [
                {"name": category.name, "url": url_for(category.website_url)}
                for category in categories
                if category.website_url
            ],
        }


class AfkarySmartSearchShop(WebsiteSale):

    def _add_search_subdomains_hook(self, search):
        domain = afk_key_domain(request.env, "afk_search_key", search)
        native = super()._add_search_subdomains_hook(search)
        if native:
            domain = Domain.OR([domain, Domain(native)])
        return domain

    def _shop_lookup_products(self, options, post, search, website):
        if search and not post.get("order"):
            # No sort order chosen by the customer: most relevant first.
            website = website.with_context(afk_relevance=True)
        return super()._shop_lookup_products(options, post, search, website)

    @route()
    def shop(self, page=0, category=None, search="", min_price=0.0, max_price=0.0, tags="",
             on_sale=None, in_stock=None, **post):
        search = clean_query(search)
        response = super().shop(
            page=page, category=category, search=search, min_price=min_price,
            max_price=max_price, tags=tags, on_sale=on_sale, in_stock=in_stock, **post,
        )
        self._afk_log_search(search, page, response)
        return response

    def _afk_log_search(self, search, page, response):
        """Record a shop search once: first page, not the AJAX reload, not bots."""
        if not search or int(page or 0) > 1:
            return
        httprequest = request.httprequest
        if httprequest.path.startswith("/shop/reload") or httprequest.method != "GET":
            return
        user_agent = (httprequest.user_agent.string or "").lower()
        if not user_agent or any(marker in user_agent for marker in _BOT_MARKERS):
            return
        qcontext = getattr(response, "qcontext", None) or {}
        if "search_count" not in qcontext:
            return
        request.env["afkary.search.log"]._log_search(
            search, qcontext.get("search_count"), request.env.website, request.env.lang
        )
