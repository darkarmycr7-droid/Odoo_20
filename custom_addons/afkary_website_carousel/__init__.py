from lxml import etree

CATEGORY_ROW = "afk_cats_row"
ROOM_ROW = "afk_rooms_row"
PRODUCTS_BLOCK = "afk_products"
PRODUCTS_IN_GRID = "5"
PRODUCTS_IN_CAROUSEL = "10"


def _has_class(name):
    return f"contains(concat(' ', normalize-space(@class), ' '), ' {name} ')"


def _toggle_class(el, name, enabled):
    """Add or remove a class; return whether the element changed."""
    classes = el.get("class").split()
    if enabled == (name in classes):
        return False
    if enabled:
        classes.append(name)
    else:
        classes.remove(name)
    el.set("class", " ".join(classes))
    return True


def _update_pages(env, marker, update):
    """Run ``update(tree)`` on the pages containing ``marker``.

    Only attributes change, so the texts (and their Arabic translations), images
    and links of the page are kept as they are.
    """
    views = env["ir.ui.view"].with_context(active_test=False, lang="en_US").search(
        [("type", "=", "qweb"), ("arch_db", "like", marker)]
    )
    for view in views:
        tree = etree.fromstring(view.arch_db)
        if update(tree):
            view.arch_db = etree.tostring(tree, encoding="unicode")


def _set_cards_carousel(env, row_class, enabled):
    def update(tree):
        rows = tree.xpath(f"//*[{_has_class(row_class)}]")
        return any([_toggle_class(row, "afk_carousel", enabled) for row in rows])

    _update_pages(env, row_class, update)


def _set_new_arrivals_carousel(env, enabled):
    """The "New Arrivals" Products block: five products fill the row, so it also
    loads ten to have something to scroll to (a number chosen by staff is kept)."""
    newest = env.ref("website_sale.dynamic_filter_newest_arrivals", raise_if_not_found=False)
    if not newest:
        return
    before, after = PRODUCTS_IN_GRID, PRODUCTS_IN_CAROUSEL
    if not enabled:
        before, after = after, before

    def update(tree):
        changed = False
        for block in tree.xpath(f"//*[{_has_class(PRODUCTS_BLOCK)}][@data-filter-id='{newest.id}']"):
            if _toggle_class(block, "afk_products_carousel", enabled):
                changed = True
                if block.get("data-number-of-records") == before:
                    block.set("data-number-of-records", after)
        return changed

    _update_pages(env, PRODUCTS_BLOCK, update)


def post_init_hook(env):
    _set_cards_carousel(env, CATEGORY_ROW, True)
    _set_cards_carousel(env, ROOM_ROW, True)
    _set_new_arrivals_carousel(env, True)


def uninstall_hook(env):
    _set_cards_carousel(env, CATEGORY_ROW, False)
    _set_cards_carousel(env, ROOM_ROW, False)
    _set_new_arrivals_carousel(env, False)
