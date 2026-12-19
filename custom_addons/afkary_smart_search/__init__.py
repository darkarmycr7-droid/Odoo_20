from . import controllers, models

HEADER_SUGGESTION_LIMIT = 8


def _post_init_hook(env):
    """Point the header search at the shop (products + categories, Enter opens
    /shop with its filters) and show a compact list of suggestions."""
    websites = env["website"].search([])
    websites.filtered(lambda w: w.header_search_type == "all").header_search_type = "products"
    websites.filtered(
        lambda w: not w.header_search_limit or w.header_search_limit > HEADER_SUGGESTION_LIMIT
    ).header_search_limit = HEADER_SUGGESTION_LIMIT
