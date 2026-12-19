import logging

from werkzeug.exceptions import NotFound

from odoo.fields import Domain
from odoo.http import request, route

from odoo.addons.afkary_ai_product_finder.controllers.main import AfkaryAiFinderController

from ..tools.clip import ModelError
from ..tools.images import ImageRejected

_logger = logging.getLogger(__name__)

SESSION_KEY = "afk_visual_searches"
KEPT_SEARCHES = 10
FILTER_LISTS = ("categories", "brands", "colors", "attributes")


def _ids(values, kind=int, limit=50):
    if not isinstance(values, list):
        return []
    result = []
    for value in values[:limit]:
        try:
            result.append(kind(value))
        except (TypeError, ValueError):
            continue
    return result


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number < 1e9 else None


class AfkaryVisualSearchController(AfkaryAiFinderController):
    """The finder's controller is extended, not replaced: both share the cart route."""

    def _vs_options(self):
        return request.env.website._afk_vs_options()

    def _vs_errors(self):
        _ = request.env._
        max_mb = request.env.website.sudo().afk_vs_max_upload_mb
        return {
            "empty": _("Please choose a photo first."),
            "size": _("This photo is too large. Please use a photo smaller than %s MB.", max_mb),
            "format": _("This file type is not supported. Please use a JPG, PNG or WEBP photo."),
            "small": _("This photo is too small to recognise anything. Please use a larger photo."),
            "large": _("This photo is too large to process. Please use a smaller photo."),
            "corrupt": _("This photo could not be read. It may be damaged; please try another one."),
            "busy": _("You have searched with many photos in a short time. Please wait a few minutes and try again."),
            "disabled": _("Search by photo is not available at the moment. Please use the search bar."),
            "failed": _("Something went wrong while reading your photo. Please try again."),
        }

    def _vs_error(self, code, status=400):
        return request.make_json_response({"error": code, "message": self._vs_errors()[code]}, status=status)

    def _vs_search(self, token):
        return request.env["afkary.visual.search"]._find(token, request.session.get(SESSION_KEY, []))

    # ------------------------------------------------------------------
    # Pages and searches
    # ------------------------------------------------------------------

    @route("/shop/visual-search", type="http", auth="public", website=True, sitemap=False, readonly=True)
    def afk_visual_search_page(self, **kwargs):
        options = self._vs_options()
        if not options:
            raise NotFound()
        return request.render("afkary_visual_product_search.visual_search_page", {"afk_vs_options": options})

    @route("/shop/visual-search/upload", type="http", auth="public", website=True, methods=["POST"], sitemap=False)
    def afk_visual_search_upload(self, image=None, mode="similar", message="", source="upload", **kwargs):
        options = self._vs_options()
        if not options:
            return self._vs_error("disabled", 403)
        if (source == "camera" and not options["camera"]) or (source != "camera" and not options["upload"]):
            return self._vs_error("disabled", 403)
        max_bytes = options["max_mb"] * 1024 * 1024
        length = request.httprequest.content_length
        if length and length > max_bytes + 64 * 1024:
            return self._vs_error("size", 413)
        if not image or not hasattr(image, "read"):
            return self._vs_error("empty")
        data = image.read(max_bytes + 1)  # never more than the limit in memory
        website = request.env.website
        Search = request.env["afkary.visual.search"]
        client = Search._hash(request.httprequest.remote_addr or "")
        if Search._recent_count(website, client) >= website.sudo().afk_vs_rate_limit:
            return self._vs_error("busy", 429)
        try:
            search = request.env["afkary.visual.engine"]._search(
                data, mode=mode, message=message if isinstance(message, str) else "", source=source,
                client=request.httprequest.remote_addr or "")
        except ImageRejected as error:
            return self._vs_error(error.code, 413 if error.code == "size" else 400)
        except ModelError:
            _logger.exception("Visual search: the image model is not available")
            return self._vs_error("disabled", 503)
        finally:
            del data
        tokens = [*request.session.get(SESSION_KEY, []), search.token][-KEPT_SEARCHES:]
        request.session[SESSION_KEY] = tokens
        return request.make_json_response({"token": search.token})

    @route("/shop/visual-search/results", type="jsonrpc", auth="public", website=True, readonly=True)
    def afk_visual_search_results(self, token=None, filters=None, offset=0, message=None, mode=None):
        search = self._vs_search(token)
        if not search or not self._vs_options():
            return {"expired": True, "message": request.env._(
                "This search is no longer available. Please search with your photo again.")}
        filters = filters if isinstance(filters, dict) else {}
        clean = {key: _ids(filters.get(key), str if key == "colors" else int) for key in FILTER_LISTS}
        clean.update(
            price_min=_number(filters.get("price_min")), price_max=_number(filters.get("price_max")),
            in_stock=bool(filters.get("in_stock")))
        offset = max(0, min(int(offset) if isinstance(offset, int) else 0, 1000))
        if message is not None:
            message = request.env["afkary.visual.search"]._clean_message(
                " ".join(message.split()) if isinstance(message, str) else "")
        engine = request.env["afkary.visual.engine"]
        mode = mode if mode in ("similar", "exact") else search.mode
        result = engine._results(search, clean, offset, message, mode)
        result.update(
            observations=engine._observations(search),
            keyword=engine._keyword(search),
            mode=mode,
            message=search.message if message is None else message,
            quality=(search.analysis or {}).get("quality", []),
            texts=self._vs_texts(result),
        )
        return result

    def _vs_texts(self, result):
        _ = request.env._
        notices = {
            "no_exact": _("We couldn't find an exact match, but here are some similar products you may like."),
            "no_match": _("We couldn't find a suitable product for this photo."),
            "unrelated": _("This photo doesn't seem to show a product we sell."),
        }
        unmet = {
            "price_max": _("within your budget"), "price_min": _("in your price range"),
            "in_stock": _("in stock"), "on_sale": _("on sale"), "cheaper": _("cheaper"),
            "same_brand": _("from the same brand"), "color": _("in the colour you asked for"),
            "material": _("in the material you asked for"), "brand": _("from the brand you asked for"),
            "other_color": _("in another colour"),
        }
        return {
            "notice": notices.get(result["notice"], ""),
            "unmet": _("No similar product is available %s. Here are the closest ones.",
                       ", ".join(unmet[key] for key in result["unmet"])) if result["unmet"] else "",
        }

    @route("/shop/visual-search/viewed", type="jsonrpc", auth="public", website=True)
    def afk_visual_search_viewed(self, token=None, template_id=None):
        search = self._vs_search(token)
        if not search or not isinstance(template_id, int):
            return False
        found = {c["template_id"] for c in search.candidates or []}
        template = self._vs_template(template_id)
        if template_id in found and template:
            done = request.session.get("afk_visual_viewed", [])
            key = f"{search.id}:{template_id}"
            if key not in done:
                request.env["afkary.visual.event"]._log(search, "view", template)
                request.session["afk_visual_viewed"] = [*done, key][-50:]
        return True

    def _vs_template(self, template_id):
        domain = request.env["afkary.ai.finder"]._visible_products_domain()
        return request.env["product.template"].search(domain & Domain("id", "=", template_id), limit=1)

    @route()
    def add_to_cart(self, product_template_id, product_id, quantity, *args, afk_visual=None, **kwargs):
        """Record products added from a visual search; the cart itself is unchanged."""
        if not afk_visual:
            return super().add_to_cart(product_template_id, product_id, quantity, *args, **kwargs)
        before = request.cart.cart_quantity if request.cart else 0
        result = super().add_to_cart(product_template_id, product_id, quantity, *args, **kwargs)
        added = result.get("cart_quantity", 0) - before
        search = self._vs_search(afk_visual)
        template = self._vs_template(product_template_id) if isinstance(product_template_id, int) else None
        if added > 0 and search and template:
            request.env["afkary.visual.event"]._log(search, "cart", template, added, request.cart)
        return result
