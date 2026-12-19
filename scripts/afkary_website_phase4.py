"""Afkary website redesign, Phase 4 (pages, navigation, shop and product pages).

Run inside an Odoo shell (after Phases 1-3):
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase4.py

What it does, in English and Arabic (docs/afkary-website-redesign.md, sections 7-10):
  1. Header "Sales 2": charcoal announcement line, logo + search row, menu row.
  2. Main menu with mega menus (Home Décor, Kitchen & Dining, Gifts, Shop by Room).
  3. Homepage built from native blocks (all editable in Website > Edit).
  4. Footer (Shop / Customer service / Visit us) and copyright line.
  5. Pages: About, Delivery, Returns & exchanges, FAQ, Store locations,
     Privacy policy; Terms & conditions go in the company's default terms,
     which Odoo shows at /terms (the checkout links there).
  6. Shop grid (4 columns desktop, 2 mobile, square images, sidebar filters)
     and product page options.
  7. PLACEHOLDER_IMAGES=True: drawn placeholder images for products,
     categories and banners, only where no image exists yet. Their file
     names contain "placeholder": replace them with real photos.

Text in [square brackets] is a placeholder for facts we don't have yet
(phone, store address, return days...). Search the site for "[" before launch.
Re-running the script rewrites the pages it owns: once staff start editing
pages in the website editor, set REWRITE_PAGES = False.
"""
import os
import sys

from lxml import etree, html as lhtml

from odoo.tools.binary import BinaryBytes  # Odoo 20: binary fields take raw bytes wrapped in this

sys.path.insert(0, os.path.expanduser("~/odoo20/scripts"))
import afkary_placeholders as ph  # noqa: E402

WEBSITE_ID = 1
PLACEHOLDER_IMAGES = True
REWRITE_PAGES = True
YEAR = 2026
# Facts still to confirm: shown on the site in [brackets] until filled in.
WHATSAPP = None          # e.g. "+965 5000 0000"
EMAIL = None             # e.g. "hello@afkary.com"
RETURN_DAYS = None       # e.g. 14

AR = "ar_001"
MODULE = "__afkary__"
IMD = env["ir.model.data"]
website = env["website"].browse(WEBSITE_ID)
W = website.with_context(website_id=website.id)
View = env["ir.ui.view"].with_context(website_id=website.id, active_test=False)
slug = env["ir.http"]._slug


def log(msg):
    print(f"[phase4] {msg}")


def ensure(xmlid, model, vals, ar=None):
    rec = env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False)
    if rec:
        rec.write(vals)
    else:
        rec = env[model].create(vals)
        IMD.create({"module": MODULE, "name": xmlid, "model": model, "res_id": rec.id, "noupdate": True})
    if ar:
        rec.with_context(lang=AR).write(ar)
    return rec


def ref(xmlid):
    return env.ref(f"{MODULE}.{xmlid}")


def terms_of(field, value):
    terms = []
    field.translate(lambda term: terms.append(term) or term, value)
    return terms


def translate(record, field, en_value, ar_value):
    """Arabic for a translatable HTML/XML field, phrase by phrase."""
    en_terms = terms_of(record._fields[field], en_value)
    ar_terms = terms_of(record._fields[field], ar_value)
    if len(en_terms) != len(ar_terms):
        log(f"WARNING {record._name}({record.id}).{field}: {len(en_terms)} EN vs {len(ar_terms)} AR phrases")
    mapping = {en: ar for en, ar in zip(en_terms, ar_terms) if en != ar}
    if mapping:
        record.update_field_translations(field, {AR: mapping})


def bilingual(build):
    """build(T) -> markup; T(en, ar) picks the language. Returns (en, ar)."""
    return build(lambda en, ar: en), build(lambda en, ar: ar)


def toggle_views(enable=(), disable=()):
    def find(keys):
        return View.search([("key", "in", list(keys))] + website.website_domain()).filter_duplicate()
    if disable:
        find(disable).filtered("active").write({"active": False})
    if enable:
        find(enable).filtered(lambda v: not v.active).write({"active": True})


def website_view(key):
    """The website's own copy of a view (created on first write, like the editor does)."""
    return View.search([("key", "=", key)] + website.website_domain()).filter_duplicate()


def write_arch(key, en_arch, ar_arch):
    """Write a view's arch for this website (copy-on-write), then its Arabic."""
    website_view(key).write({"arch_db": en_arch})
    view = website_view(key)          # the website's own copy, created by the write if needed
    if view.website_id and view.arch_fs:
        # The copy still points at Odoo's source file: with dev_mode "xml" the
        # server would render the file and ignore this content (new_page() does the same).
        view.arch_fs = False
    translate(view, "arch_db", en_arch, ar_arch)
    return view


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def cat_url(xid):
    return f"/shop/category/{slug(ref(xid))}"


def tag_url(*xids):
    return "/shop?tags=" + ",".join(slug(ref(x)) for x in xids)


NEW_IN_URL = "/shop?order=publish_date+desc"
OFFERS_URL = "/shop?on_sale=1"
threshold = ref("carrier_central").amount
FREE_OVER = f"{threshold:.3f}"
whatsapp = WHATSAPP or "[+965 XXXX XXXX]"
email = EMAIL or "[hello@afkary.com]"
return_days = str(RETURN_DAYS) if RETURN_DAYS else "[14]"

# 1. Images ----------------------------------------------------------------------
def image(key, make):
    """Public image attachment, created once; returns its URL."""
    att = env.ref(f"{MODULE}.img_{key}", raise_if_not_found=False)
    if not att:
        att = ensure(f"img_{key}", "ir.attachment", {
            "name": f"afkary-placeholder-{key}.jpg",
            "raw": make(),
            "mimetype": "image/jpeg",
            "public": True,
            "res_model": "ir.ui.view",
        })
    return f"/web/image/{att.id}-{att.checksum[:8]}/afkary-placeholder-{key}.jpg"


P = ph
PRODUCT_SHAPES = {
    "p_vase": ("vase", P.TAUPE), "p_bottle_vase": ("bottle", P.SAND), "p_pampas": ("pampas", P.OLIVE),
    "p_candle": ("candle", P.IVORY), "p_cushion": ("cushion", P.CLAY), "p_basket": ("basket", P.SAND),
    "p_serving_tray": ("tray", P.TAUPE), "p_plates": ("plates", P.BEIGE), "p_jar": ("jar", P.OLIVE),
    "p_dallah": ("dallah", P.SAND), "p_towel": ("towel", P.IVORY), "p_organiser": ("organiser", P.SAND),
    "p_gift_set": ("gift", P.TAUPE), "p_girgian_bag": ("bag", P.SAND), "p_stacking": ("rainbow", P.SAND),
    "p_lunchbox": ("lunchbox", P.IVORY),
}
CATEGORY_SCENES = {   # 4:5 cards: (background, objects)
    "cat_home_decor": (P.BEIGE, [("vase", P.TAUPE), ("pampas", P.OLIVE)]),
    "cat_kitchen": (P.STUDIO, [("plates", P.BEIGE), ("jar", P.OLIVE)]),
    "cat_household": (P.BEIGE, [("towel", P.IVORY), ("basket", P.SAND)]),
    "cat_gifts": (P.STUDIO, [("gift", P.TAUPE), ("candle", P.IVORY)]),
    "cat_kids": (P.BEIGE, [("rainbow", P.SAND), ("lunchbox", P.IVORY)]),
    "cat_lifestyle": (P.STUDIO, [("organiser", P.SAND), ("bottle", P.SAND)]),
    "cat_seasonal": (P.DEEP_OLIVE, [("dallah", P.SAND), ("bag", P.SAND)]),
}
IMG = {}
if PLACEHOLDER_IMAGES:
    filled = 0
    for xid, (shape, colour) in PRODUCT_SHAPES.items():
        tmpl = env.ref(f"{MODULE}.{xid}", raise_if_not_found=False)
        if tmpl and not tmpl.image_1920:
            tmpl.image_1920 = BinaryBytes(ph.product_image(shape, colour))
            filled += 1
    for xid, (bg, objects) in CATEGORY_SCENES.items():
        IMG[xid] = image(xid, lambda bg=bg, objects=objects, xid=xid: ph.scene_image(
            800, 1000, "", bg=bg, objects=objects, dark=bg == P.DEEP_OLIVE))
        cat = ref(xid)
        if not cat.image_1920:
            cat.image_1920 = BinaryBytes(ph.scene_image(800, 1000, "", bg=bg, objects=objects,
                                                             dark=bg == P.DEEP_OLIVE))
            filled += 1
    IMG["hero"] = image("hero", lambda: ph.scene_image(
        1600, 1000, "Placeholder · hero photo 1600×1000",
        objects=[("vase", P.TAUPE), ("candle", P.IVORY), ("basket", P.SAND)]))
    IMG["ramadan"] = image("ramadan", lambda: ph.scene_image(
        1200, 800, "Placeholder · campaign photo 1200×800", bg=P.DEEP_OLIVE,
        objects=[("dallah", P.SAND), ("tray", P.TAUPE)], dark=True))
    for key, bg, objs in [("girgian", P.BEIGE, [("bag", P.SAND), ("bag", P.CLAY)]),
                          ("eid", P.STUDIO, [("gift", P.TAUPE), ("candle", P.IVORY)]),
                          ("national", P.BEIGE, [("vase", P.OLIVE), ("tray", P.SAND)])]:
        IMG[key] = image(key, lambda bg=bg, objs=objs, key=key: ph.scene_image(
            960, 540, f"Placeholder · {key} 960×540", bg=bg, objects=objs))
    IMG["room_living"] = image("room_living", lambda: ph.scene_image(
        1200, 1200, "Placeholder · living room 1200×1200",
        objects=[("cushion", P.CLAY), ("vase", P.TAUPE), ("basket", P.SAND)]))
    for key, bg, objs in [("room_kitchen", P.STUDIO, [("plates", P.BEIGE), ("jar", P.OLIVE)]),
                          ("room_bedroom", P.BEIGE, [("cushion", P.SAND), ("candle", P.IVORY)]),
                          ("room_bathroom", P.STUDIO, [("towel", P.IVORY), ("bottle", P.OLIVE)]),
                          ("room_outdoor", P.BEIGE, [("dallah", P.SAND), ("tray", P.TAUPE)])]:
        IMG[key] = image(key, lambda bg=bg, objs=objs, key=key: ph.scene_image(
            800, 600, f"Placeholder · {key[5:]} 800×600", bg=bg, objects=objs))
    IMG["gifts"] = image("gifts", lambda: ph.scene_image(
        1200, 800, "Placeholder · gift flat-lay 1200×800", bg=P.STUDIO,
        objects=[("gift", P.TAUPE), ("candle", P.IVORY), ("gift", P.SAND)]))
    IMG["about"] = image("about", lambda: ph.scene_image(
        1200, 800, "Placeholder · store or team photo 1200×800",
        objects=[("basket", P.SAND), ("vase", P.TAUPE)]))
    log(f"placeholder images ready ({filled} products/categories had no image)")

# Placeholder logo: a Playfair "AFKARY" wordmark, set once (a logo uploaded later is kept).
if PLACEHOLDER_IMAGES and not env.ref(f"{MODULE}.img_logo", raise_if_not_found=False):
    playfair = env["ir.attachment"].search(
        [("name", "like", "google-font-s-playfairdisplay-%nuFiD%"), ("mimetype", "=", "font/woff2")],
        order="file_size desc", limit=1)          # latin subset, upright
    font_path = playfair._full_path(playfair.store_fname) if playfair.store_fname else None
    logo = ph.wordmark("AFKARY", font_path)
    image("logo", lambda: logo)
    website.logo = BinaryBytes(logo)
    log("placeholder logo set (AFKARY wordmark)")

# 2. Theme: header Sales 2 with charcoal announcement line ------------------------
Assets = env["website.assets"].with_context(website_id=website.id)
Assets.make_scss_customization("/website/static/src/scss/options/colors/user_color_palette.scss", {
    "header-sales_two": 5,                 # top line of the header on charcoal
    # Olive panels (combination 3): ivory text and buttons.
    "o-cc3-headings": "o-color-4", "o-cc3-text": "o-color-4",
    "o-cc3-link": "o-color-4", "o-cc3-btn-primary": "o-color-4",
})
Assets.make_scss_customization("/website/static/src/scss/options/user_values.scss", {
    "header-template": "'sales_two'",
})
HEADER_TEMPLATES = [f"website.template_header_{n}" for n in (
    "default", "hamburger", "boxed", "stretch", "vertical", "search",
    "sales_one", "sales_two", "sales_three", "sales_four", "sidebar")]
toggle_views(
    enable=["website.template_header_sales_two", "website.header_text_element",
            "website.header_language_selector", "website.header_search_box"],
    disable=[t for t in HEADER_TEMPLATES if t != "website.template_header_sales_two"]
    + ["website.header_social_links", "website.header_call_to_action"],
)

announcement = bilingual(lambda T: (
    T(f"Free delivery on orders over {FREE_OVER} KD", f"توصيل مجاني للطلبات فوق {FREE_OVER} د.ك")
    + " · " + T("Delivery to all six governorates", "التوصيل لجميع المحافظات الست")
    + " · " + T("Cash on delivery available", "الدفع عند الاستلام متاح")))
text_view = website_view("website.header_text_element")
tree = etree.fromstring(text_view.arch_db)
small = tree.xpath("//t[@t-if=\"_txt_elt_content == 'sentence'\"]//small")[0]
small.text = announcement[0]
en_arch = etree.tostring(tree, encoding="unicode")
small.text = announcement[1]
ar_arch = etree.tostring(tree, encoding="unicode")
write_arch("website.header_text_element", en_arch, ar_arch)
log("header: Sales 2, announcement line, language selector")

# 3. Menu with mega menus ----------------------------------------------------------
def mega(T, columns, card):
    """columns: [(title(en,ar), [(url, en, ar)])]; card: (img, url, en, ar)."""
    cols = "".join(f"""
                <div class="col-12 col-lg-3 py-2">
                    <p class="h6 text-uppercase small fw-semibold mb-3">{esc(T(*title))}</p>
                    <nav class="nav flex-column">{''.join(
                        f'<a href="{url}" class="nav-link px-0 py-1" data-name="Menu Item">{esc(T(en, ar))}</a>'
                        for url, en, ar in links)}</nav>
                </div>""" for title, links in columns)
    img, url, en, ar = card
    span = 12 - 3 * len(columns)
    return f"""<section class="s_mega_menu_multi_menus py-4 o_colored_level o_cc o_cc1" data-name="Multi-Menus">
        <div class="container">
            <div class="row">{cols}
                <div class="col-12 col-lg-{span} py-2">
                    <a href="{url}" class="d-block text-reset text-decoration-none">
                        <img src="{img}" class="img img-fluid rounded w-100" style="aspect-ratio: 16 / 9; object-fit: cover;" alt="{esc(T(en, ar))}" loading="lazy"/>
                        <p class="mt-2 mb-0 fw-semibold">{esc(T(en, ar))} {T('→', '←')}</p>
                    </a>
                </div>
            </div>
        </div>
    </section>"""


def children(xid):
    return [(f"/shop/category/{slug(c)}", c.with_context(lang="en_US").name, c.with_context(lang=AR).name)
            for c in ref(xid).child_id.sorted("sequence")]


ROOMS = [("tag_living", "Living room", "غرفة المعيشة"), ("tag_kitchen", "Kitchen", "المطبخ"),
         ("tag_bedroom", "Bedroom", "غرفة النوم"), ("tag_bathroom", "Bathroom", "الحمّام"),
         ("tag_outdoor", "Outdoor & diwaniya", "الخارجية والديوانية")]
OCCASIONS = [("tag_ramadan", "Ramadan", "رمضان"), ("tag_eid", "Eid", "العيد"),
             ("tag_girgian", "Girgian", "القرقيعان"), ("tag_national", "National Day", "العيد الوطني")]
room_links = [(tag_url(x), en, ar) for x, en, ar in ROOMS]
occasion_links = [(tag_url(x), en, ar) for x, en, ar in OCCASIONS]
SHOP_BY_TYPE = ("Shop by type", "تسوّق حسب النوع")
MENU = [  # (xmlid, en, ar, url, mega(T) or None)
    ("menu_new", "New In", "وصل حديثاً", NEW_IN_URL, None),
    ("menu_home_decor", "Home Décor", "ديكور المنزل", cat_url("cat_home_decor"), lambda T: mega(T, [
        (SHOP_BY_TYPE, children("cat_home_decor")),
        (("Shop by room", "تسوّق حسب الغرفة"), room_links[:3] + room_links[4:]),
    ], (IMG.get("cat_home_decor", ""), cat_url("cat_winter"), "Winter collection", "تشكيلة الشتاء"))),
    ("menu_kitchen", "Kitchen & Dining", "المطبخ والمائدة", cat_url("cat_kitchen"), lambda T: mega(T, [
        (SHOP_BY_TYPE, children("cat_kitchen")),
        (("Hosting", "الضيافة"), [(tag_url("tag_ramadan"), "Ramadan table", "مائدة رمضان"),
                                  (tag_url("tag_eid"), "Eid gatherings", "عزائم العيد"),
                                  (tag_url("tag_outdoor"), "Diwaniya", "الديوانية")]),
    ], (IMG.get("ramadan", ""), tag_url("tag_ramadan"), "Ramadan at home", "رمضان في البيت"))),
    ("menu_household", "Household", "مستلزمات المنزل", cat_url("cat_household"), None),
    ("menu_gifts", "Gifts", "الهدايا", cat_url("cat_gifts"), lambda T: mega(T, [
        (SHOP_BY_TYPE, children("cat_gifts")),
        (("By occasion", "حسب المناسبة"), occasion_links
         + [(tag_url("tag_under10"), "Gifts under 10 KD", "هدايا بأقل من 10 د.ك")]),
    ], (IMG.get("gifts", ""), tag_url("tag_under10"), "The gift edit", "مختارات الهدايا"))),
    ("menu_kids", "Kids & Toys", "الأطفال والألعاب", cat_url("cat_kids"), None),
    ("menu_rooms", "Shop by Room", "تسوّق حسب الغرفة", "/shop", lambda T: mega(T, [
        (("Rooms", "الغرف"), room_links),
        (("Occasions", "المناسبات"), occasion_links),
    ], (IMG.get("room_living", ""), tag_url("tag_living"), "Living room", "غرفة المعيشة"))),
    ("menu_seasonal", "Ramadan & Eid", "رمضان والعيد", cat_url("cat_ramadan"), None),
    ("menu_offers", "Offers", "العروض", OFFERS_URL, None),
]
Menu = env["website.menu"]
root = website.menu_id
ours = []
for seq, (xid, en, ar, url, mega_fn) in enumerate(MENU, start=1):
    vals = {"name": en, "url": url, "parent_id": root.id, "website_id": website.id, "sequence": seq * 10}
    menu = ensure(xid, "website.menu", vals, ar={"name": ar})
    if mega_fn:
        en_html, ar_html = bilingual(mega_fn)
        menu.write({"mega_menu_content": en_html})
        translate(menu, "mega_menu_content", en_html, ar_html)
    else:
        menu.mega_menu_content = False
    ours.append(menu.id)
others = root.child_id.filtered(lambda m: m.id not in ours)
if others:
    log(f"removed menu items: {others.mapped('name')}")
    others.unlink()
log(f"menu: {len(MENU)} items, {sum(1 for m in MENU if m[4])} mega menus")

# 4. Pages -------------------------------------------------------------------------
def section_title(T, eyebrow, title, link=None):
    more = (f'<a href="{link[0]}" class="text-reset fw-semibold">{esc(T(*link[1:]))} {T("→", "←")}</a>'
            if link else "")
    eyebrow_html = (f'<p class="small text-uppercase fw-semibold mb-2 text-o-color-2">{esc(T(*eyebrow))}</p>'
                    if eyebrow else "")
    return f"""<div class="d-flex flex-wrap align-items-end justify-content-between gap-2 mb-4">
                <div>{eyebrow_html}<h2 class="mb-0">{esc(T(*title))}</h2></div>{more}</div>"""


def products_block(T, classes, title, eyebrow, link, data):
    """Native "Products" dynamic block, rendered from Odoo's own snippet template."""
    key = "website_sale.s_dynamic_snippet_products_grid" if "grid" in classes else \
        "website_sale.s_dynamic_snippet_products_carousel"
    root_el = lhtml.fragment_fromstring(str(env["ir.qweb"].with_context(website_id=website.id)._render(
        key, {"website": website})).strip())
    design = [c for c in SHOP_DESIGN.split() if c != "o_wsale_products_opt_has_description"]
    keep = [c for c in root_el.get("class").split() if not c.startswith("o_wsale_products_opt_")
            and c not in ("pt64", "pb64")]
    root_el.set("class", " ".join(keep + design + ["pt48", "pb48"]))
    root_el.attrib.pop("id", None)
    for k, v in data.items():
        root_el.set(k, v)
    title_el = root_el.xpath(".//section[contains(@class,'s_dynamic_snippet_title')]")[0]
    for child in list(title_el):
        title_el.remove(child)
    title_el.set("class", title_el.get("class").replace("flex-column", "flex-column w-100"))
    title_el.append(lhtml.fragment_fromstring(section_title(T, eyebrow, title, link)))
    tmpl = root_el.xpath(".//div[contains(@class,'dynamic_snippet_template')]")[0]
    for child in list(tmpl):
        tmpl.remove(child)
    return lhtml.tostring(root_el, encoding="unicode")


SHOP_DESIGN = " ".join([
    "o_wsale_products_opt_layout_catalog", "o_wsale_products_opt_design_thumbs",
    "o_wsale_products_opt_name_color_regular", "o_wsale_products_opt_rounded_1",
    "o_wsale_products_opt_thumb_cover", "o_wsale_products_opt_img_secondary_show",
    "o_wsale_products_opt_img_hover_zoom_out_light", "o_wsale_products_opt_has_wishlist",
    "o_wsale_products_opt_wishlist_fixed", "o_wsale_products_opt_actions_subtle",
    # Add to cart shows on hover. Odoo 20 needs it on: without it the
    # wishlist button shows its text label and overflows the card.
    "o_wsale_products_opt_has_cta", "o_wsale_products_opt_actions_onhover",
    "o_wsale_products_opt_cc1",
])
PRODUCT_TEMPLATE = "website_sale.dynamic_filter_template_product_product_products_item"
best_ribbon = ref("ribbon_best")
newsletter = env["mailing.list"].search([], order="id", limit=1) if "mailing.list" in env else None


def home(T):
    arrow = T("→", "←")
    cats = [("cat_home_decor", "Home Décor", "ديكور المنزل"), ("cat_kitchen", "Kitchen & Dining", "المطبخ والمائدة"),
            ("cat_household", "Household", "مستلزمات المنزل"), ("cat_gifts", "Gifts & Accessories", "الهدايا والإكسسوارات"),
            ("cat_kids", "Kids & Toys", "الأطفال والألعاب"), ("cat_lifestyle", "Lifestyle", "أسلوب الحياة")]
    cat_cards = "".join(f"""
                <div class="col-4 col-lg-2 pb-3">
                    <a href="{cat_url(x)}" class="d-block text-reset text-decoration-none">
                        <img src="{IMG.get(x, '')}" class="img img-fluid rounded w-100" style="aspect-ratio: 4 / 5; object-fit: cover;" alt="{esc(T(en, ar))}" loading="lazy"/>
                        <p class="mt-2 mb-0 fw-medium">{esc(T(en, ar))}</p>
                    </a>
                </div>""" for x, en, ar in cats)
    trust = [("local_shipping", ("Delivery across Kuwait", "التوصيل في جميع أنحاء الكويت"),
              ("All six governorates", "لجميع المحافظات الست")),
             ("credit_card", ("Secure payment", "دفع آمن"), ("KNET, Visa, Mastercard", "كي نت، فيزا، ماستركارد")),
             ("oi_whatsapp", ("WhatsApp support", "دعم عبر واتساب"), ("[Sat–Thu, 9am–10pm]", "[السبت–الخميس، 9 ص–10 م]")),
             ("swap_horiz", ("Easy exchanges", "استبدال سهل"),
              (f"Within {return_days} days, in store or online", f"خلال {return_days} يوماً، في المعرض أو أونلاين"))]
    trust_cols = "".join(f"""
                <div class="col-6 col-lg-3 py-2 d-flex gap-3 align-items-start">
                    <i class="oi oi-fw fs-4 text-o-color-2" data-icon="{icon}" role="img"></i>
                    <div><p class="mb-0 fw-semibold">{esc(T(*title))}</p><p class="mb-0 small text-muted">{esc(T(*sub))}</p></div>
                </div>""" for icon, title, sub in trust)
    tiles = [("girgian", "tag_girgian", "Girgian bags & treats", "أكياس وحلويات القرقيعان"),
             ("eid", "tag_eid", "Eid gifting", "هدايا العيد"),
             ("national", "tag_national", "National & Liberation Day", "العيد الوطني وعيد التحرير")]
    tile_cols = "".join(f"""
                <div class="col-12 col-lg-4 pt-4">
                    <a href="{tag_url(tag)}" class="d-block text-reset text-decoration-none">
                        <img src="{IMG.get(img, '')}" class="img img-fluid rounded w-100" style="aspect-ratio: 16 / 9; object-fit: cover;" alt="{esc(T(en, ar))}" loading="lazy"/>
                        <p class="mt-2 mb-0 fw-semibold">{esc(T(en, ar))} {arrow}</p>
                    </a>
                </div>""" for img, tag, en, ar in tiles)

    def room(img, tag, en, ar, ratio):
        return f"""<a href="{tag_url(tag)}" class="d-block position-relative text-reset text-decoration-none">
                        <img src="{IMG.get(img, '')}" class="img img-fluid rounded w-100" style="aspect-ratio: {ratio}; object-fit: cover;" alt="{esc(T(en, ar))}" loading="lazy"/>
                        <span class="badge rounded-pill bg-o-color-4 text-o-color-5 position-absolute bottom-0 start-0 m-3 px-3 py-2 fw-semibold">{esc(T(en, ar))} {arrow}</span>
                    </a>"""
    small_rooms = "".join(f'<div class="col-6 pb-3">{room(i, t, en, ar, "4 / 3")}</div>' for i, t, en, ar in [
        ("room_kitchen", "tag_kitchen", "Kitchen", "المطبخ"), ("room_bedroom", "tag_bedroom", "Bedroom", "غرفة النوم"),
        ("room_bathroom", "tag_bathroom", "Bathroom", "الحمّام"),
        ("room_outdoor", "tag_outdoor", "Outdoor & diwaniya", "الخارجية والديوانية")])
    news = ""
    if newsletter:
        news = f"""
    <section class="s_newsletter_block s_newsletter_list o_cc o_cc1 pt64 pb64" data-list-id="{newsletter.id}" data-snippet="s_newsletter_block" data-name="Newsletter Block">
        <div class="container">
            <div class="row">
                <div class="col-lg-6 offset-lg-3 text-center">
                    <h2>{esc(T("Be first to new collections", "كن أول من يكتشف التشكيلات الجديدة"))}</h2>
                    <p class="text-muted">{esc(T("New arrivals, seasonal launches and members-only offers. No spam.", "وصل حديثاً، إطلاقات المواسم وعروض خاصة للمشتركين. بدون رسائل مزعجة."))}</p>
                    <div data-vxml="001" data-list-id="{newsletter.id}" data-name="Newsletter Form" class="s_newsletter_subscribe_form s_newsletter_list js_subscribe" data-snippet="s_newsletter_subscribe_form">
                        <div class="js_subscribed_wrap d-none">
                            <p class="h5 text-center text-success"><i class="oi" data-icon="check_circle" role="img"></i> {esc(T("Thanks for subscribing!", "شكراً لاشتراكك!"))}</p>
                        </div>
                        <div class="js_subscribe_wrap">
                            <div class="input-group">
                                <input type="email" name="email" placeholder="{esc(T('Your email address', 'بريدك الإلكتروني'))}" class="s_newsletter_subscribe_form_input js_subscribe_value form-control"/>
                                <a role="button" href="#" class="js_subscribe_btn o_submit btn btn-primary">{esc(T("Subscribe", "اشترك"))}</a>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>"""
    return f"""
    <section class="s_text_image o_cc o_cc2 pt64 pb64" data-snippet="s_text_image" data-name="Hero">
        <div class="container">
            <div class="row align-items-center">
                <div class="col-lg-5 pt16 pb16">
                    <p class="small text-uppercase fw-semibold mb-3 text-o-color-2">{esc(T("Winter collection 2026", "تشكيلة شتاء 2026"))}</p>
                    <h1 class="display-4">{esc(T("Warmth, made at home.", "دفء يُصنع في البيت."))}</h1>
                    <p class="lead">{esc(T("Soft throws, candlelight and slow mornings. Pieces chosen to make every room feel lived in.", "بطانيات ناعمة وضوء شموع وصباحات هادئة. قطع مختارة لتجعل كل غرفة نابضة بالحياة."))}</p>
                    <p class="d-flex flex-wrap gap-2 mb-0">
                        <a href="{cat_url('cat_winter')}" class="btn btn-primary btn-lg">{esc(T("Shop the collection", "تسوّق التشكيلة"))}</a>
                        <a href="{NEW_IN_URL}" class="btn btn-outline-primary btn-lg">{esc(T("New arrivals", "وصل حديثاً"))}</a>
                    </p>
                </div>
                <div class="col-lg-7 pt16 pb16">
                    <img src="{IMG.get('hero', '')}" class="img img-fluid rounded w-100" alt="{esc(T('Winter collection', 'تشكيلة الشتاء'))}" loading="eager"/>
                </div>
            </div>
        </div>
    </section>
    <section class="s_features o_cc o_cc1 pt32 pb32 border-bottom" data-snippet="s_features" data-name="Trust strip">
        <div class="container">
            <div class="row">{trust_cols}
            </div>
        </div>
    </section>
    <section class="s_three_columns o_cc o_cc1 pt64 pb32" data-snippet="s_three_columns" data-name="Shop by category">
        <div class="container">
            {section_title(T, None, ("Shop by category", "تسوّق حسب الفئة"), ("/shop", "View all categories", "عرض جميع الفئات"))}
            <div class="row">{cat_cards}
            </div>
        </div>
    </section>
    {products_block(T, "grid", ("New arrivals", "وصل حديثاً"), ("Just landed", "جديدنا"), (NEW_IN_URL, "Shop all new in", "تسوّق كل الجديد"), {
        "data-snippet": "s_dynamic_snippet_products_grid", "data-name": "New arrivals",
        "data-filter-id": str(env.ref("website_sale.dynamic_filter_newest_arrivals").id),
        "data-template-key": PRODUCT_TEMPLATE, "data-number-of-records": "8",
        "data-grid-columns": "4", "data-mobile-columns": "2", "data-product-category-id": "all"})}
    <section class="s_text_image o_cc o_cc3 pt64 pb64" data-snippet="s_text_image" data-name="Seasonal collection">
        <div class="container">
            <div class="row align-items-center">
                <div class="col-lg-7 pt16 pb16">
                    <img src="{IMG.get('ramadan', '')}" class="img img-fluid rounded w-100" alt="{esc(T('Ramadan at home', 'رمضان في البيت'))}" loading="lazy"/>
                </div>
                <div class="col-lg-5 pt16 pb16">
                    <p class="small text-uppercase fw-semibold mb-3">{esc(T("Seasonal collection", "تشكيلة الموسم"))}</p>
                    <h2 class="display-5">{esc(T("Ramadan at home", "رمضان في البيت"))}</h2>
                    <p class="lead">{esc(T("Lanterns, serveware and table settings for iftar and ghabga gatherings.", "فوانيس وأواني تقديم وتنسيقات مائدة لعزائم الفطور والغبقة."))}</p>
                    <p><a href="{tag_url('tag_ramadan')}" class="btn btn-primary btn-lg">{esc(T("Explore Ramadan", "اكتشف تشكيلة رمضان"))}</a></p>
                </div>
            </div>
            <div class="row">{tile_cols}
            </div>
        </div>
    </section>
    {products_block(T, "carousel", ("Best sellers", "الأكثر مبيعاً"), ("Loved in Kuwait", "الأكثر طلباً في الكويت"), ("/shop", "Shop all", "تسوّق الكل"), {
        "data-snippet": "s_dynamic_snippet_products_carousel", "data-name": "Best sellers",
        "data-filter-id": str(env.ref("website_sale.dynamic_filter_all_products").id),
        "data-template-key": PRODUCT_TEMPLATE, "data-number-of-records": "12",
        "data-number-of-elements": "4", "data-number-of-elements-small-devices": "2",
        "data-carousel-interval": "5000", "data-product-category-id": "all",
        "data-product-ribbon-ids": f'[{{"id": {best_ribbon.id}, "name": "{best_ribbon.name}"}}]'})}
    <section class="s_images_mosaic o_cc o_cc1 pt48 pb48" data-snippet="s_images_mosaic" data-name="Shop by room">
        <div class="container">
            {section_title(T, None, ("Shop by room", "تسوّق حسب الغرفة"), None)}
            <div class="row">
                <div class="col-lg-6 pb-3">{room("room_living", "tag_living", "Living room", "غرفة المعيشة", "1 / 1")}</div>
                <div class="col-lg-6">
                    <div class="row">{small_rooms}</div>
                </div>
            </div>
        </div>
    </section>
    <section class="s_text_image o_cc o_cc2 pt64 pb64" data-snippet="s_text_image" data-name="Promotional banner">
        <div class="container">
            <div class="row align-items-center">
                <div class="col-lg-5 pt16 pb16">
                    <p class="small text-uppercase fw-semibold mb-3 text-o-color-2">{esc(T("The gift edit", "مختارات الهدايا"))}</p>
                    <h2 class="display-5">{esc(T("Thoughtful gifts, all under 10 KD", "هدايا مميزة، جميعها بأقل من 10 د.ك"))}</h2>
                    <p class="lead">{esc(T("Gift wrapping and a handwritten card on request.", "تغليف الهدايا وبطاقة مكتوبة بخط اليد عند الطلب."))}</p>
                    <p><a href="{tag_url('tag_under10')}" class="btn btn-primary btn-lg">{esc(T("Shop gifts", "تسوّق الهدايا"))}</a></p>
                </div>
                <div class="col-lg-6 offset-lg-1 pt16 pb16">
                    <img src="{IMG.get('gifts', '')}" class="img img-fluid rounded w-100" alt="{esc(T('Gift ideas', 'أفكار هدايا'))}" loading="lazy"/>
                </div>
            </div>
        </div>
    </section>{news}
"""


def text_page(T, title, intro, blocks):
    """Simple content page: title + intro + (heading, body html) blocks."""
    body = "".join(f"<h2 class=\"h4 mt-5\">{esc(T(*h))}</h2>{T(*b)}" for h, b in blocks)
    return f"""
    <section class="s_title o_cc o_cc2 pt64 pb48" data-snippet="s_title" data-name="Title">
        <div class="container">
            <h1 class="display-5 mb-3">{esc(T(*title))}</h1>
            <p class="lead mb-0 col-lg-8 px-0">{esc(T(*intro))}</p>
        </div>
    </section>
    <section class="s_text_block o_cc o_cc1 pt32 pb80" data-snippet="s_text_block" data-name="Text">
        <div class="container">
            <div class="row"><div class="col-lg-8">{body}</div></div>
        </div>
    </section>
"""


zones = [ref(x) for x in ("carrier_central", "carrier_south", "carrier_jahra")]


def delivery_page(T):
    rows = "".join(
        f"<tr><td>{esc(c.with_context(lang='en_US' if T('a', 'b') == 'a' else AR).name.split(': ', 1)[-1])}</td>"
        f"<td>{c.fixed_price:.3f} {T('KD', 'د.ك')}</td></tr>" for c in zones)
    table = (f'<table class="table"><thead><tr><th>{T("Governorate", "المحافظة")}</th>'
             f'<th>{T("Delivery fee", "رسوم التوصيل")}</th></tr></thead><tbody>{rows}</tbody></table>')
    return text_page(T, ("Delivery information", "معلومات التوصيل"),
                     ("We deliver to every area of Kuwait, Saturday to Thursday.",
                      "نوصّل إلى جميع مناطق الكويت من السبت إلى الخميس."), [
        (("Fees", "الرسوم"), (
            f"<p>Delivery is free on orders over {FREE_OVER} KD. Below that, the fee depends on your governorate:</p>{table}",
            f"<p>التوصيل مجاني للطلبات فوق {FREE_OVER} د.ك. وللطلبات الأقل، تعتمد الرسوم على المحافظة:</p>{table}")),
        (("When will my order arrive?", "متى يصل طلبي؟"), (
            "<p>Orders placed before [2pm] are usually delivered the next working day. You'll see the estimated date at checkout. We deliver Saturday to Thursday, 9am to 9pm.</p>",
            "<p>الطلبات قبل الساعة [2 ظهراً] تصل عادةً في يوم العمل التالي، وسترى موعد التوصيل المتوقع عند إتمام الطلب. نوصّل من السبت إلى الخميس، من 9 صباحاً حتى 9 مساءً.</p>")),
        (("Paying on delivery", "الدفع عند الاستلام"), (
            "<p>You can pay by cash or KNET card when your order arrives, or pay online with KNET, Visa or Mastercard.</p>",
            "<p>يمكنك الدفع نقداً أو ببطاقة كي نت عند وصول الطلب، أو الدفع أونلاين عبر كي نت أو فيزا أو ماستركارد.</p>")),
        (("Your address", "عنوانك"), (
            "<p>Choose your governorate and area at checkout, then add block, street, avenue and house number. Our driver will call you on arrival.</p>",
            "<p>اختر المحافظة والمنطقة عند إتمام الطلب، ثم أضف القطعة والشارع والجادة ورقم المنزل. سيتصل بك السائق عند الوصول.</p>")),
    ])


PAGES = [  # (xmlid, url, title en, title ar, meta en, meta ar, builder(T))
    ("page_about", "/about-us", "About Afkary", "عن أفكاري",
     "Afkary: home accessories, kitchenware and gifts for modern living in Kuwait.",
     "أفكاري: إكسسوارات منزلية وأدوات مطبخ وهدايا لأسلوب حياة عصري في الكويت.",
     lambda T: text_page(T, ("About Afkary", "عن أفكاري"),
                         ("Home accessories, kitchenware and gifts for modern living in Kuwait.",
                          "إكسسوارات منزلية وأدوات مطبخ وهدايا لأسلوب حياة عصري في الكويت."), [
         (("Our story", "قصتنا"), (
             f'<p>[Two or three sentences on how Afkary started, and what makes it different.]</p><img src="{IMG.get("about", "")}" class="img img-fluid rounded w-100 my-3" alt="Afkary" loading="lazy"/>',
             f'<p>[جملتان أو ثلاث عن بداية أفكاري وما يميّزها.]</p><img src="{IMG.get("about", "")}" class="img img-fluid rounded w-100 my-3" alt="أفكاري" loading="lazy"/>')),
         (("What we choose", "ما نختاره"), (
             "<p>Calm, practical pieces in natural tones: things that look good together and last. We add new arrivals every week and seasonal collections for Ramadan, Eid, Girgian and National Day.</p>",
             "<p>قطع عملية هادئة بألوان طبيعية، تتناسق معاً وتدوم طويلاً. نضيف منتجات جديدة كل أسبوع، وتشكيلات موسمية لرمضان والعيد والقرقيعان والعيد الوطني.</p>")),
         (("Visit us", "زورونا"), (
             '<p>See our <a href="/stores">store locations</a>, or message us on WhatsApp ' + whatsapp + '.</p>',
             '<p>اطّلع على <a href="/stores">مواقع معارضنا</a>، أو راسلنا عبر واتساب ' + whatsapp + '.</p>')),
     ])),
    ("page_delivery", "/delivery", "Delivery information", "معلومات التوصيل",
     f"Delivery across Kuwait, free over {FREE_OVER} KD. Fees, delivery days and cash on delivery.",
     f"التوصيل في جميع أنحاء الكويت، مجاناً فوق {FREE_OVER} د.ك. الرسوم وأيام التوصيل والدفع عند الاستلام.",
     delivery_page),
    ("page_returns", "/returns", "Returns & exchanges", "الإرجاع والاستبدال",
     "How to return or exchange an Afkary order.", "كيفية إرجاع أو استبدال طلب من أفكاري.",
     lambda T: text_page(T, ("Returns & exchanges", "الإرجاع والاستبدال"),
                         (f"Changed your mind? You can exchange or return most items within {return_days} days.",
                          f"غيّرت رأيك؟ يمكنك استبدال أو إرجاع معظم المنتجات خلال {return_days} يوماً."), [
         (("Exchanges", "الاستبدال"), (
             f"<p>Bring the item, unused and in its original packaging, with your receipt or order number to any Afkary store within {return_days} days, or message us on WhatsApp and we'll arrange a pick-up.</p>",
             f"<p>أحضر المنتج غير مستخدم وفي تغليفه الأصلي مع الفاتورة أو رقم الطلب إلى أي معرض لأفكاري خلال {return_days} يوماً، أو راسلنا عبر واتساب لترتيب الاستلام.</p>")),
         (("Refunds", "استرداد المبلغ"), (
             "<p>[Refund method and timing: for example, to the original card within 7 working days, or as store credit.]</p>",
             "<p>[طريقة ومدة الاسترداد: مثلاً إلى البطاقة الأصلية خلال 7 أيام عمل، أو كرصيد في المتجر.]</p>")),
         (("Items we can't take back", "منتجات لا يمكن إرجاعها"), (
             "<p>[For example: candles and fragrances once opened, personalised items, food.]</p>",
             "<p>[مثلاً: الشموع والمعطرات بعد فتحها، المنتجات المخصصة، المواد الغذائية.]</p>")),
         (("Damaged on arrival?", "وصل المنتج تالفاً؟"), (
             f"<p>Send us a photo on WhatsApp {whatsapp} within 48 hours and we'll replace it free of charge.</p>",
             f"<p>أرسل لنا صورة عبر واتساب {whatsapp} خلال 48 ساعة وسنستبدله مجاناً.</p>")),
     ])),
    ("page_faq", "/faq", "Frequently asked questions", "الأسئلة الشائعة",
     "Answers about delivery, payment, returns and orders at Afkary.",
     "إجابات عن التوصيل والدفع والإرجاع والطلبات في أفكاري.",
     lambda T: text_page(T, ("Frequently asked questions", "الأسئلة الشائعة"),
                         ("Can't find your answer? Message us on WhatsApp.", "لم تجد إجابتك؟ راسلنا عبر واتساب."), [
         (("How much is delivery?", "كم رسوم التوصيل؟"), (
             f'<p>From {min(z.fixed_price for z in zones):.3f} KD depending on your governorate, and free over {FREE_OVER} KD. See <a href="/delivery">delivery information</a>.</p>',
             f'<p>تبدأ من {min(z.fixed_price for z in zones):.3f} د.ك حسب المحافظة، ومجانية فوق {FREE_OVER} د.ك. اطّلع على <a href="/delivery">معلومات التوصيل</a>.</p>')),
         (("How can I pay?", "ما طرق الدفع؟"), (
             "<p>KNET, Visa and Mastercard online, or cash / KNET on delivery.</p>",
             "<p>كي نت وفيزا وماستركارد أونلاين، أو نقداً / كي نت عند الاستلام.</p>")),
         (("Do I need an account?", "هل أحتاج إلى حساب؟"), (
             "<p>No. You can check out as a guest. An account lets you track orders and save addresses.</p>",
             "<p>لا، يمكنك الشراء كزائر. الحساب يتيح لك تتبع طلباتك وحفظ عناوينك.</p>")),
         (("Can I return or exchange?", "هل يمكنني الإرجاع أو الاستبدال؟"), (
             f'<p>Yes, within {return_days} days. See <a href="/returns">returns &amp; exchanges</a>.</p>',
             f'<p>نعم، خلال {return_days} يوماً. اطّلع على <a href="/returns">الإرجاع والاستبدال</a>.</p>')),
         (("Do you gift wrap?", "هل تغلّفون الهدايا؟"), (
             "<p>[Yes, gift wrapping and a handwritten card on request: add a note at checkout.]</p>",
             "<p>[نعم، نغلّف الهدايا ونضيف بطاقة مكتوبة عند الطلب: أضف ملاحظة عند إتمام الطلب.]</p>")),
         (("Where are your stores?", "أين معارضكم؟"), (
             '<p>See <a href="/stores">store locations</a>.</p>', '<p>اطّلع على <a href="/stores">مواقع المعارض</a>.</p>')),
     ])),
    ("page_stores", "/stores", "Store locations", "مواقع المعارض",
     "Visit Afkary stores in Kuwait: addresses and opening hours.",
     "زوروا معارض أفكاري في الكويت: العناوين وأوقات العمل.",
     lambda T: text_page(T, ("Store locations", "مواقع المعارض"),
                         ("Come and see the collections in person.", "تفضّلوا بزيارتنا لمشاهدة التشكيلات عن قرب."), [
         (("[Branch name, area]", "[اسم الفرع، المنطقة]"), (
             "<p>[Full address, block, street]<br/>[Opening hours: Saturday to Thursday 10am–10pm, Friday 4pm–10pm]<br/>[Google Maps link]</p>",
             "<p>[العنوان الكامل، القطعة، الشارع]<br/>[أوقات العمل: السبت إلى الخميس 10 ص–10 م، الجمعة 4 م–10 م]<br/>[رابط خرائط جوجل]</p>")),
     ])),
    ("page_privacy", "/privacy", "Privacy policy", "سياسة الخصوصية",
     "How Afkary uses and protects your personal data.", "كيف تستخدم أفكاري بياناتك الشخصية وتحميها.",
     lambda T: text_page(T, ("Privacy policy", "سياسة الخصوصية"),
                         ("[Draft: to be reviewed by your legal adviser before launch.]",
                          "[مسودة: يجب مراجعتها من مستشارك القانوني قبل الإطلاق.]"), [
         (("What we collect", "البيانات التي نجمعها"), (
             "<p>Your name, phone, email and delivery address when you order or subscribe, and anonymous browsing statistics.</p>",
             "<p>اسمك ورقم هاتفك وبريدك الإلكتروني وعنوان التوصيل عند الطلب أو الاشتراك، وإحصاءات تصفح مجهولة الهوية.</p>")),
         (("How we use it", "كيف نستخدمها"), (
             "<p>To deliver your orders, contact you about them, and, only if you subscribe, send news and offers. We never sell your data.</p>",
             "<p>لتوصيل طلباتك والتواصل معك بشأنها، ولإرسال الأخبار والعروض فقط إذا اشتركت. لا نبيع بياناتك أبداً.</p>")),
         (("Payments", "المدفوعات"), (
             "<p>Card payments are processed by our payment provider; we don't store card numbers.</p>",
             "<p>تتم معالجة الدفع بالبطاقات عبر مزوّد الدفع، ولا نحتفظ بأرقام البطاقات.</p>")),
         (("Your choices", "خياراتك"), (
             f"<p>Unsubscribe from any email, or ask us to correct or delete your data: {email}.</p>",
             f"<p>يمكنك إلغاء الاشتراك من أي رسالة، أو طلب تصحيح بياناتك أو حذفها: {email}.</p>")),
     ])),
]


# /terms is Odoo's own page (account app): it shows the company's "Default Terms &
# Conditions" (Settings > Invoicing), the same text printed on quotations/invoices.
TERMS_BLOCKS = [
    (("Orders and prices", "الطلبات والأسعار"), (
        "<p>Prices are in Kuwaiti dinars (KD). An order is confirmed when you receive our confirmation email. If an item is out of stock after you order, we'll contact you and refund it.</p>",
        "<p>الأسعار بالدينار الكويتي (د.ك). يُعتبر الطلب مؤكداً عند استلامك رسالة التأكيد. إذا نفد منتج بعد طلبك، سنتواصل معك ونسترد قيمته.</p>")),
    (("Payment", "الدفع"), (
        "<p>We accept KNET, Visa and Mastercard online, and cash or KNET on delivery.</p>",
        "<p>نقبل كي نت وفيزا وماستركارد أونلاين، والدفع نقداً أو بكي نت عند الاستلام.</p>")),
    (("Delivery", "التوصيل"), (
        '<p>See <a href="/delivery">delivery information</a> for fees and timings.</p>',
        '<p>اطّلع على <a href="/delivery">معلومات التوصيل</a> لمعرفة الرسوم والمواعيد.</p>')),
    (("Returns", "الإرجاع"), (
        '<p>See <a href="/returns">returns &amp; exchanges</a>.</p>',
        '<p>اطّلع على <a href="/returns">الإرجاع والاستبدال</a>.</p>')),
    (("Contact", "التواصل"), (
        f"<p>Afkary, Kuwait · WhatsApp {whatsapp} · {email}</p>",
        f"<p>أفكاري، الكويت · واتساب {whatsapp} · {email}</p>")),
     ]


def terms_html(T):
    note = T("[Draft: to be reviewed by your legal adviser before launch.]",
             "[مسودة: يجب مراجعتها من مستشارك القانوني قبل الإطلاق.]")
    return f"<p><em>{esc(note)}</em></p>" + "".join(
        f"<h2 class=\"h4 mt-4\">{esc(T(*h))}</h2>{T(*b)}" for h, b in TERMS_BLOCKS)


def write_page_view(key, body_en, body_ar):
    tree = etree.fromstring(website_view(key).arch_db)
    wrap = tree.xpath("//div[@id='wrap']")[0]

    def arch_with(body):
        for child in list(wrap):
            wrap.remove(child)
        wrap.text = None
        for el in lhtml.fragments_fromstring(body):
            if isinstance(el, str):
                continue
            wrap.append(etree.fromstring(lhtml.tostring(el, encoding="unicode", method="xml")))
        return etree.tostring(tree, encoding="unicode")
    en_arch, ar_arch = arch_with(body_en), arch_with(body_ar)
    return write_arch(key, en_arch, ar_arch)


if REWRITE_PAGES:
    home_view = write_page_view("website.homepage", *bilingual(home))
    env["website.page"].search([("view_id", "=", home_view.id)]).write({
        "website_meta_title": "Afkary | Home décor, kitchenware & gifts in Kuwait"})
    log("homepage written")

    Page = env["website.page"].with_context(website_id=website.id)
    for xid, url, title_en, title_ar, meta_en, meta_ar, build in PAGES:
        page = Page.search([("url", "=", url)] + website.website_domain(), limit=1)
        if not page:
            res = W.new_page(name=url.strip("/"), page_title=title_en, add_menu=False)
            page = env["website.page"].browse(res["page_id"])
        page.write({"is_published": True, "website_indexed": True})
        view = write_page_view(page.view_id.key, *bilingual(build))
        view.name = title_en
        # A shared page (e.g. /privacy) gets its own copy for this website on first edit.
        page = Page.search([("url", "=", url), ("website_id", "=", website.id)], limit=1) or page
        page.write({"website_meta_title": f"{title_en} | Afkary",
                    "website_meta_description": meta_en})
        page.with_context(lang=AR).write({"website_meta_title": f"{title_ar} | أفكاري",
                                          "website_meta_description": meta_ar})
        if not env.ref(f"{MODULE}.{xid}", raise_if_not_found=False):
            IMD.create({"module": MODULE, "name": xid, "model": "website.page", "res_id": page.id, "noupdate": True})
    log(f"pages: {', '.join(p[1] for p in PAGES)}")

    company = website.company_id
    en_html, ar_html = bilingual(terms_html)
    company.write({"terms_type": "html", "invoice_terms_html": en_html})
    translate(company, "invoice_terms_html", en_html, ar_html)
    env["ir.config_parameter"].sudo().set_bool("account.use_invoice_terms", True)
    stale = env.ref(f"{MODULE}.page_terms", raise_if_not_found=False)
    if stale:                       # created by an earlier version of this script
        view = stale.view_id
        stale.unlink()
        view.unlink()
    log("terms & conditions: company default terms, shown at /terms")

# 5. Footer and copyright -----------------------------------------------------------
def footer(T):
    def col(title, links, width="col-lg-2"):
        items = "".join(f'<li class="mb-2"><a href="{u}">{esc(T(en, ar))}</a></li>' for u, en, ar in links)
        return f"""<div class="{width} col-6 pb16"><h5 class="h6 text-uppercase small fw-semibold mb-3">{esc(T(*title))}</h5><ul class="list-unstyled">{items}</ul></div>"""
    return f"""<section class="s_text_block pt64 pb32" data-snippet="s_text_block" data-name="Footer">
        <div class="container">
            <div class="row">
                <div class="col-lg-4 col-12 pb24">
                    <p class="h3 mb-3" style="letter-spacing: .14em;">AFKARY</p>
                    <p>{esc(T("Home accessories, kitchenware and gifts for modern living in Kuwait.", "إكسسوارات منزلية وأدوات مطبخ وهدايا لأسلوب حياة عصري في الكويت."))}</p>
                    <p class="mb-1"><i class="oi oi-fw me-2" data-icon="oi_whatsapp"></i><span class="o_force_ltr">{esc(whatsapp)}</span></p>
                    <p class="mb-1"><i class="oi oi-fw me-2" data-icon="mail"></i>{esc(email)}</p>
                </div>
                {col(("Shop", "تسوّق"), [(NEW_IN_URL, "New In", "وصل حديثاً"), (cat_url("cat_home_decor"), "Home Décor", "ديكور المنزل"),
                    (cat_url("cat_kitchen"), "Kitchen & Dining", "المطبخ والمائدة"), (cat_url("cat_gifts"), "Gifts", "الهدايا"),
                    (OFFERS_URL, "Offers", "العروض")])}
                {col(("Customer service", "خدمة العملاء"), [("/delivery", "Delivery information", "معلومات التوصيل"),
                    ("/returns", "Returns & exchanges", "الإرجاع والاستبدال"), ("/my/orders", "Track your order", "تتبّع طلبك"),
                    ("/faq", "FAQs", "الأسئلة الشائعة"), ("/contactus", "Contact us", "اتصل بنا")], "col-lg-3")}
                {col(("Visit us", "زورونا"), [("/stores", "Store locations", "مواقع المعارض"),
                    ("/about-us", "About Afkary", "عن أفكاري")], "col-lg-3")}
            </div>
        </div>
    </section>"""


footer_view = website_view("website.template_footer_links")
tree = etree.fromstring(footer_view.arch_db)
footer_div = tree.xpath("//div[@id='footer']")[0]


def footer_arch(body):
    for child in list(footer_div):
        footer_div.remove(child)
    footer_div.append(etree.fromstring(body))
    return etree.tostring(tree, encoding="unicode")


f_en, f_ar = bilingual(footer)
en_arch, ar_arch = footer_arch(f_en), footer_arch(f_ar)
write_arch("website.template_footer_links", en_arch, ar_arch)

copy_view = website_view("website.footer_copyright_company_name")
tree = etree.fromstring(copy_view.arch_db)
span = tree.xpath("//span[contains(@class,'o_footer_copyright_name')]")[0]


def copyright_arch(T):
    for child in list(span):
        span.remove(child)
    span.text = None
    inner = etree.fromstring(
        f'<span>© {YEAR} {esc(T("Afkary, Kuwait", "أفكاري، الكويت"))} · '
        f'<a href="/privacy">{esc(T("Privacy policy", "سياسة الخصوصية"))}</a> · '
        f'<a href="/terms">{esc(T("Terms & conditions", "الشروط والأحكام"))}</a> · '
        f'{esc(T("KNET · Visa · Mastercard · Cash on delivery", "كي نت · فيزا · ماستركارد · الدفع عند الاستلام"))}</span>')
    span.append(inner)
    return etree.tostring(tree, encoding="unicode")


en_arch, ar_arch = bilingual(copyright_arch)
write_arch("website.footer_copyright_company_name", en_arch, ar_arch)
log("footer and copyright written")

# 6. Shop and product pages (Website > Shop > Edit, Product > Edit) ---------------
website.write({
    "shop_ppr": 4,
    "shop_ppg": 24,
    "shop_gap": "24px",
    "shop_default_sort": "website_sequence asc",
    "shop_opt_products_design_classes": SHOP_DESIGN,
    "product_page_image_layout": "carousel",
    "product_page_image_width": "50_pc",
    "product_page_image_ratio": "1_1",
    "product_page_image_ratio_mobile": "1_1",
    "product_page_image_roundness": "small",
    "product_page_image_spacing": "small",
})
toggle_views(
    enable=["website_sale.products_categories", "website_sale.products_attributes",
            "website_sale.filter_products_price", "website_sale.filter_products_tags",
            "website_sale.sort", "website_sale.search",
            "website_sale.carousel_product_indicators_left", "website_sale.product_buy_now",
            "website_sale.product_picture_magnify_click", "website_sale.product_add_to_wishlist"],
    disable=["website_sale.products_mobile_cols_single", "website_sale.products_categories_top",
             "website_sale.products_attributes_top", "website_sale.product_add_to_compare",
             "website_sale.carousel_product_indicators_bottom"],
)
log("shop: 4 columns (2 on mobile), 24 per page, sidebar categories and filters; product page options")

# A shell script doesn't notify the running Odoo server: tell it to drop its
# cached templates, menus and routes, or it keeps serving the old pages.
env.registry._signal_changes(env.cr, ["default", "templates", "routing", "assets"])
env.cr.commit()
log("done")
