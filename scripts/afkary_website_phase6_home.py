"""Afkary website, Phase 6: homepage, header and footer from the approved mockups.

Mockups: "Afkary Home Décor Marketplace Homepage" (desktop) and
"Afkary Mobile Home Décor Experience" (mobile).

Needs the module afkary_website_home (header templates, styles, photos), then
run inside an Odoo shell, after Phases 1-5:
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase6_home.py

What it does, in English and Arabic:
  1. Theme colours (warm brown / cream), header + footer colour combinations,
     language links shown inline ("العربية | English"), new "Afkary" logo.
  2. Top bar text: Delivery across Kuwait | Free delivery over X KWD.
  3. Main menu: Home Décor, Kitchenware, Household, Gifts, Toys, Seasonal,
     New Arrivals, Offers (the "All Categories" button lists every category).
  4. Homepage: hero slider, trust strip, shop by category, Winter + Ramadan
     banners, New Arrivals (live products), shop by room, newsletter.
  5. Footer: brand, Shop / Customer service / About columns (collapsible on
     mobile), WhatsApp, store locations, social links, accepted payments.
  6. Five sample products from the mockup (tag "Sample data").

Everything stays editable in Website > Edit. Re-running rewrites the homepage,
header text and footer: set REWRITE_PAGES = False once staff edit them.
"""
from lxml import etree, html as lhtml

from odoo.tools.binary import BinaryBytes

WEBSITE_ID = 1
REWRITE_PAGES = True
SAMPLE_PRODUCTS = True
FREE_DELIVERY_OVER = 20.0          # KD, from the mockup ("Free Delivery on Orders 20.000 KWD+")
WHATSAPP_DISPLAY = "1800006"       # from the mockup: confirm before launch
WHATSAPP_LINK = "https://wa.me/9651800006"
SOCIAL = {                          # placeholders until the real accounts are known
    "instagram": "https://www.instagram.com/",
    "snapchat-ghost": "https://www.snapchat.com/",
    "tiktok": "https://www.tiktok.com/",
    "youtube-play": "https://www.youtube.com/",
}
YEAR = 2026

AR = "ar_001"
MODULE = "__afkary__"
IMG = "/afkary_website_home/static/img"
IMD = env["ir.model.data"]
website = env["website"].browse(WEBSITE_ID)
View = env["ir.ui.view"].with_context(website_id=website.id, active_test=False)


def log(msg):
    print(f"[phase6] {msg}")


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


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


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
    return build(lambda en, ar: en), build(lambda en, ar: ar)


def toggle_views(enable=(), disable=()):
    def find(keys):
        return View.search([("key", "in", list(keys))] + website.website_domain()).filter_duplicate()
    if disable:
        find(disable).filtered("active").write({"active": False})
    if enable:
        find(enable).filtered(lambda v: not v.active).write({"active": True})


def website_view(key):
    return View.search([("key", "=", key)] + website.website_domain()).filter_duplicate()


def write_arch(key, en_arch, ar_arch):
    website_view(key).write({"arch_db": en_arch})
    view = website_view(key)
    if view.website_id and view.arch_fs:
        view.arch_fs = False      # dev_mode "xml" would render the source file instead
    translate(view, "arch_db", en_arch, ar_arch)
    return view


def cat_url(xid):
    return f"/shop/category/{env['ir.http']._slug(ref(xid))}"


def tag_url(*xids):
    return "/shop?tags=" + ",".join(env["ir.http"]._slug(ref(x)) for x in xids)


NEW_IN_URL = "/shop?order=publish_date+desc"
OFFERS_URL = "/shop?on_sale=1"


def svg(paths, cls=""):
    return (f'<svg class="afk_icon {cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{paths}</svg>')


ICON = {
    "truck": '<path d="M2 6.5h11.5v9.5H2zM13.5 9.5h4.2l3.3 3.4v3.1h-7.5"/><circle cx="6" cy="17.5" r="1.8"/><circle cx="17.5" cy="17.5" r="1.8"/>',
    "gift": '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v8.5h14V12M12 8v12.5M12 8S10.6 3.8 8 3.8a2.1 2.1 0 0 0 0 4.2h4zm0 0s1.4-4.2 4-4.2a2.1 2.1 0 0 1 0 4.2h-4z"/>',
    "shield": '<path d="M12 3 4.5 6v5.5c0 4.4 3.1 8.2 7.5 9.5 4.4-1.3 7.5-5.1 7.5-9.5V6z"/><path d="m8.8 12 2.2 2.2 4.3-4.4"/>',
    "headset": '<path d="M4 14v-2a8 8 0 0 1 16 0v2"/><rect x="2.8" y="13" width="4.2" height="6" rx="1.6"/><rect x="17" y="13" width="4.2" height="6" rx="1.6"/><path d="M19 19c0 1.6-2.2 2.6-5.5 2.6"/>',
    "returns": '<path d="M20 10.5A8 8 0 0 0 5.6 6.3L3.5 8.6M3.5 4v4.6h4.6M4 13.5a8 8 0 0 0 14.4 4.2l2.1-2.3M20.5 20v-4.6h-4.6"/>',
    "mail": '<rect x="2.5" y="5" width="19" height="14" rx="1.5"/><path d="m2.5 6.5 9.5 7 9.5-7"/>',
    "pin": '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
}

# 1. Theme ---------------------------------------------------------------------------
Assets = env["website.assets"].with_context(website_id=website.id)
Assets.make_scss_customization("/website/static/src/scss/options/colors/user_color_palette.scss", {
    "o-color-1": "#6B4A33",      # primary: warm brown (buttons, links)
    "o-color-2": "#A88B70",      # secondary: caramel
    "o-color-3": "#F4ECE5",      # light: sand (strips, panels)
    "o-color-4": "#FBF7F3",      # body background: cream
    "o-color-5": "#2B211B",      # dark: espresso (text)
    "menu": 1, "footer": 1, "copyright": 1,
    "header-sales_two": 5,
})
Assets.make_scss_customization("/website/static/src/scss/options/user_values.scss", {
    "btn-border-radius": "0.375rem", "btn-border-radius-sm": "0.375rem", "btn-border-radius-lg": "0.375rem",
    "input-border-radius": "0.5rem", "input-border-radius-sm": "0.5rem", "input-border-radius-lg": "0.5rem",
    "header-template": "'sales_two'",
})
toggle_views(
    enable=["website.template_header_sales_two", "website.header_text_element",
            "website.header_language_selector", "website.header_language_selector_inline",
            "website.header_search_box"],
    disable=["website.template_header_sales_two_align_center", "website.template_header_sales_two_align_right",
             "website.template_header_mobile_position_left", "website.template_header_mobile_align_center",
             "website.template_header_mobile_align_right", "website.header_social_links",
             "website.header_call_to_action",
             "portal.footer_language_selector"],    # the header already has the language links
)

# Logo: "Afkary" in Playfair Display (replace with the real logo in Website > Edit).
playfair = env["ir.attachment"].search(
    [("name", "like", "google-font-s-playfairdisplay-%nuFiD%"), ("mimetype", "=", "font/woff2")],
    order="file_size desc", limit=1)
if playfair and playfair.store_fname and not env.ref(f"{MODULE}.logo_afkary_v2", raise_if_not_found=False):
    import io
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(playfair._full_path(playfair.store_fname), 150)
    box = font.getbbox("Afkary")
    img = Image.new("RGBA", (box[2] - box[0] + 24, box[3] - box[1] + 24), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((12 - box[0], 12 - box[1]), "Afkary", font=font, fill=(43, 33, 27, 255))
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    website.logo = BinaryBytes(out.getvalue())
    IMD.create({"module": MODULE, "name": "logo_afkary_v2", "model": "website", "res_id": website.id, "noupdate": True})
    log("logo: Afkary wordmark")

# Free delivery threshold shown in the mockup.
carriers = env["delivery.carrier"].search([("free_over", "=", True), ("website_id", "in", [False, website.id])])
carriers.write({"amount": FREE_DELIVERY_OVER})
FREE_OVER = f"{FREE_DELIVERY_OVER:.3f}"
log(f"free delivery over {FREE_OVER} KWD on {len(carriers)} delivery methods")

# 2. Top bar text --------------------------------------------------------------------
def topbar(T):
    return (f'<span class="afk_tb_item afk_tb_hide_m">{svg(ICON["truck"])}{esc(T("Delivery Across Kuwait", "التوصيل لجميع مناطق الكويت"))}</span>'
            f'<span class="afk_tb_sep">|</span>'
            f'<span class="afk_tb_item">{svg(ICON["gift"])}{esc(T(f"Free Delivery on Orders {FREE_OVER} KWD+", f"توصيل مجاني للطلبات فوق {FREE_OVER} د.ك"))}</span>')


if REWRITE_PAGES:
    text_view = website_view("website.header_text_element")
    tree = etree.fromstring(text_view.arch_db)
    small = tree.xpath("//t[@t-if=\"_txt_elt_content == 'sentence'\"]//small")[0]

    def with_small(body):
        for child in list(small):
            small.remove(child)
        small.text = None
        small.set("class", "d-flex align-items-center")
        for el in lhtml.fragments_fromstring(body):
            small.append(etree.fromstring(lhtml.tostring(el, encoding="unicode", method="xml")))
        return etree.tostring(tree, encoding="unicode")
    en, ar = bilingual(topbar)
    write_arch("website.header_text_element", with_small(en), with_small(ar))
    log("top bar text written")

# 3. Menu ----------------------------------------------------------------------------
MENU = [
    ("menu_home_decor", "Home Décor", "ديكور المنزل", cat_url("cat_home_decor")),
    ("menu_kitchen", "Kitchenware", "أدوات المطبخ", cat_url("cat_kitchen")),
    ("menu_household", "Household", "مستلزمات المنزل", cat_url("cat_household")),
    ("menu_gifts", "Gifts", "الهدايا", cat_url("cat_gifts")),
    ("menu_kids", "Toys", "الألعاب", cat_url("cat_kids")),
    ("menu_seasonal", "Seasonal", "المواسم", cat_url("cat_seasonal")),
    ("menu_new", "New Arrivals", "وصل حديثاً", NEW_IN_URL),
    ("menu_offers", "Offers", "العروض", OFFERS_URL),
]
root = website.menu_id
ours = []
for seq, (xid, en, ar, url) in enumerate(MENU, start=1):
    menu = ensure(xid, "website.menu", {"name": en, "url": url, "parent_id": root.id,
                                         "website_id": website.id, "sequence": seq * 10,
                                         "mega_menu_content": False}, ar={"name": ar})
    ours.append(menu.id)
others = root.child_id.filtered(lambda m: m.id not in ours)
if others:
    log(f"removed menu items: {others.mapped('name')}")
    others.unlink()
log(f"menu: {len(MENU)} items")

# 4. Sample products from the mockup ------------------------------------------------
MOCK_PRODUCTS = [  # xmlid, image, en, ar, price, category
    ("p_mock_vase", "p_ceramic_vase", "Ceramic Vase", "مزهرية سيراميك", 4.5, "cat_vases"),
    ("p_mock_soap", "p_soap_dispenser", "Soap Dispenser", "موزّع صابون", 3.75, "cat_bathroom"),
    ("p_mock_basket", "p_storage_basket", "Storage Basket", "سلة تخزين", 6.9, "cat_baskets"),
    ("p_mock_mugs", "p_mug_set", "Mug Set (2 Pcs)", "طقم أكواب (قطعتان)", 3.25, "cat_tea_coffee"),
    ("p_mock_lantern", "p_lantern", "Decorative Lantern", "فانوس ديكور", 5.25, "cat_ramadan"),
]
if SAMPLE_PRODUCTS:
    import os
    from odoo.tools.misc import file_path
    for seq, (xid, img, en, ar, price, cat) in enumerate(MOCK_PRODUCTS, start=1):
        with open(file_path(f"afkary_website_home/static/img/{img}.jpg"), "rb") as fh:
            raw = fh.read()
        ensure(xid, "product.template", {
            "name": en, "list_price": price, "type": "consu", "is_published": True,
            "website_sequence": seq, "public_categ_ids": [(6, 0, ref(cat).ids)],
            "product_tag_ids": [(6, 0, ref("tag_sample").ids)],
            "image_1920": BinaryBytes(raw),
        }, ar={"name": ar})
    log(f"sample products from the mockup: {len(MOCK_PRODUCTS)} (tag 'Sample data')")

# 5. Homepage ------------------------------------------------------------------------
SHOP_DESIGN = " ".join([
    "o_wsale_products_opt_layout_catalog", "o_wsale_products_opt_design_thumbs",
    "o_wsale_products_opt_name_color_regular", "o_wsale_products_opt_rounded_2",
    "o_wsale_products_opt_thumb_cover", "o_wsale_products_opt_has_wishlist",
    "o_wsale_products_opt_wishlist_fixed", "o_wsale_products_opt_has_cta",
    "o_wsale_products_opt_cc1",
])
PRODUCT_TEMPLATE = "website_sale.dynamic_filter_template_product_product_products_item"


def title_row(T, title, link=None):
    more = f'<a href="{link[0]}" class="afk_more">{esc(T(*link[1:]))}</a>' if link else ""
    return f'<div class="afk_title_row"><h2>{esc(T(*title))}</h2>{more}</div>'


def products_block(T):
    """Native "Products" block (live data: newest products), styled by afkary_website_home."""
    root_el = lhtml.fragment_fromstring(str(env["ir.qweb"].with_context(website_id=website.id)._render(
        "website_sale.s_dynamic_snippet_products_grid", {"website": website})).strip())
    keep = [c for c in root_el.get("class").split() if not c.startswith("o_wsale_products_opt_")
            and c not in ("pt64", "pb64", "pt48", "pb48")]
    root_el.set("class", " ".join(keep + SHOP_DESIGN.split() + ["afk_products", "afk_products_carousel"]))
    root_el.attrib.pop("id", None)
    for k, v in {
        "data-snippet": "s_dynamic_snippet_products_grid", "data-name": "New arrivals",
        "data-filter-id": str(env.ref("website_sale.dynamic_filter_newest_arrivals").id),
        "data-template-key": PRODUCT_TEMPLATE, "data-number-of-records": "10",
        "data-grid-columns": "5", "data-mobile-columns": "2", "data-product-category-id": "all",
    }.items():
        root_el.set(k, v)
    title_el = root_el.xpath(".//section[contains(@class,'s_dynamic_snippet_title')]")[0]
    for child in list(title_el):
        title_el.remove(child)
    title_el.set("class", title_el.get("class").replace("flex-column", "flex-column w-100"))
    title_el.append(lhtml.fragment_fromstring(title_row(T, ("New Arrivals", "وصل حديثاً"),
                                                       (NEW_IN_URL, "View All", "عرض الكل"))))
    tmpl = root_el.xpath(".//div[contains(@class,'dynamic_snippet_template')]")[0]
    for child in list(tmpl):
        tmpl.remove(child)
    return lhtml.tostring(root_el, encoding="unicode")


newsletter = env["mailing.list"].search([], order="id", limit=1) if "mailing.list" in env else None


def home(T):
    slides = [
        ("hero.jpg", ("Elegance", "الأناقة"), ("for Every Home", "لكل منزل"),
         ("Discover stylish home essentials to refresh your space", "اكتشف أساسيات منزلية أنيقة تجدّد مساحتك"), "/shop"),
        ("hero_m.jpg", ("Warm Light,", "دفء الضوء،"), ("Cozy Evenings", "وأمسيات هادئة"),
         ("Candles, lanterns and soft textures for every room", "شموع وفوانيس وأقمشة ناعمة لكل غرفة"), cat_url("cat_home_decor")),
        ("col_ramadan.jpg", ("Ramadan", "رمضان"), ("at Home", "في البيت"),
         ("Lanterns, tableware and gifts for the holy month", "فوانيس وأدوات مائدة وهدايا للشهر الفضيل"), cat_url("cat_ramadan")),
    ]
    items = "".join(f"""
            <div class="carousel-item{' active' if i == 0 else ''}">
                <div class="afk_hero_slide">
                    <img src="{IMG}/{img}" class="afk_hero_img" alt="{esc(T(*l1))} {esc(T(*l2))}" loading="{'eager' if i == 0 else 'lazy'}"/>
                    <div class="afk_hero_text">
                        <h1 class="afk_italic">{esc(T(*l1))}<br/>{esc(T(*l2))}</h1>
                        <p>{esc(T(*sub))}</p>
                        <a href="{url}" class="afk_btn">{esc(T("Shop Now", "تسوّق الآن"))}</a>
                    </div>
                </div>
            </div>""" for i, (img, l1, l2, sub, url) in enumerate(slides))
    # role/aria-selected: Odoo's carousel script (CarouselSlider) updates them on each slide.
    dots = "".join(f'<button type="button" role="tab" data-bs-target="#afk_hero_carousel" data-bs-slide-to="{i}"'
                   f'{" class=\"active\"" if i == 0 else ""} aria-selected="{"true" if i == 0 else "false"}" aria-label="{i + 1}"></button>'
                   for i in range(len(slides)))
    trust = [("truck", ("Delivery", "التوصيل"), ("Across Kuwait", "لجميع مناطق الكويت")),
             ("gift", ("Free Delivery", "توصيل مجاني"), (f"On Orders {FREE_OVER} KWD+", f"للطلبات فوق {FREE_OVER} د.ك")),
             ("shield", ("Secure", "دفع"), ("Payments", "آمن")),
             ("headset", ("Customer", "خدمة"), ("Support", "العملاء")),
             ("returns", ("Easy", "إرجاع"), ("Returns", "سهل"))]
    trust_html = "".join(f'<div class="afk_trust_item">{svg(ICON[i])}<div><strong>{esc(T(*a))}</strong>{esc(T(*b))}</div></div>'
                         for i, a, b in trust)
    cats = [("cat_home_decor", "cat_home_decor", "Home Décor", "ديكور المنزل"),
            ("cat_kitchen", "cat_kitchen", "Kitchenware", "أدوات المطبخ"),
            ("cat_household", "cat_household", "Household", "مستلزمات المنزل"),
            ("cat_gifts", "cat_gifts", "Gifts", "الهدايا"),
            ("cat_toys", "cat_kids", "Toys", "الألعاب"),
            ("cat_seasonal", "cat_seasonal", "Seasonal Collections", "تشكيلات المواسم")]
    cats_html = "".join(f'<a href="{cat_url(x)}" class="afk_cat"><img src="{IMG}/{img}.jpg" alt="{esc(T(en, ar))}" loading="lazy"/>'
                        f'<span>{esc(T(en, ar))}</span></a>' for img, x, en, ar in cats)
    collections = [("col_winter", cat_url("cat_winter"), ("Winter", "تشكيلة"), ("Collection", "الشتاء"),
                    ("Cozy essentials for the cold season", "أساسيات دافئة لموسم البرد")),
                   ("col_ramadan", cat_url("cat_ramadan"), ("Ramadan", "تشكيلة"), ("Collection", "رمضان"),
                    ("Decor, tableware & gifts for Ramadan", "ديكور وأدوات مائدة وهدايا لرمضان"))]
    col_html = "".join(f"""
                <a href="{url}" class="afk_collection">
                    <img src="{IMG}/{img}.jpg" alt="{esc(T(*l1))} {esc(T(*l2))}" loading="lazy"/>
                    <div class="afk_collection_text">
                        <h3 class="afk_italic">{esc(T(*l1))}<br/>{esc(T(*l2))}</h3>
                        <p>{esc(T(*sub))}</p>
                        <span class="afk_btn afk_btn_sm">{esc(T("Shop Now", "تسوّق الآن"))}</span>
                    </div>
                </a>""" for img, url, l1, l2, sub in collections)
    rooms = [("room_living", "tag_living", "Living Room", "غرفة المعيشة"), ("room_kitchen", "tag_kitchen", "Kitchen", "المطبخ"),
             ("room_bedroom", "tag_bedroom", "Bedroom", "غرفة النوم"), ("room_bathroom", "tag_bathroom", "Bathroom", "الحمّام"),
             ("room_outdoor", "tag_outdoor", "Outdoor", "الجلسات الخارجية")]
    rooms_html = "".join(f'<a href="{tag_url(t)}" class="afk_room"><img src="{IMG}/{img}.jpg" alt="{esc(T(en, ar))}" loading="lazy"/>'
                         f'<span>{esc(T(en, ar))}</span></a>' for img, t, en, ar in rooms)
    news = ""
    if newsletter:
        news = f"""
    <section class="afk_newsletter s_newsletter_block s_newsletter_list" data-list-id="{newsletter.id}" data-snippet="s_newsletter_block" data-name="Newsletter">
        <div class="container">
            <div class="afk_news_row">
                <p class="afk_news_title">{svg(ICON["mail"])}<span>{esc(T("Get the Latest Offers & New Arrivals", "احصل على أحدث العروض والمنتجات الجديدة"))}</span></p>
                <div data-vxml="001" data-list-id="{newsletter.id}" data-name="Newsletter Form" class="s_newsletter_subscribe_form s_newsletter_list js_subscribe" data-snippet="s_newsletter_subscribe_form">
                    <div class="js_subscribed_wrap d-none">
                        <p class="mb-0 fw-semibold text-center">{esc(T("Thanks for subscribing!", "شكراً لاشتراكك!"))}</p>
                    </div>
                    <div class="js_subscribe_wrap">
                        <div class="input-group">
                            <input type="email" name="email" placeholder="{esc(T('Enter your email address', 'أدخل بريدك الإلكتروني'))}" class="s_newsletter_subscribe_form_input js_subscribe_value form-control"/>
                            <a role="button" href="#" class="js_subscribe_btn o_submit btn">{esc(T("Subscribe", "اشترك"))}</a>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    </section>"""
    return f"""
    <section class="afk_hero" data-name="Hero slider">
        <div id="afk_hero_carousel" class="carousel slide" data-bs-ride="carousel" data-bs-interval="6000">
            <div class="carousel-inner">{items}
            </div>
            <div class="carousel-indicators">{dots}</div>
        </div>
    </section>
    <section class="afk_trust" data-name="Trust strip">
        <div class="container"><div class="afk_trust_row">{trust_html}</div></div>
    </section>
    <section class="afk_section afk_cats" data-name="Shop by category">
        <div class="container">
            {title_row(T, ("Shop by Category", "تسوّق حسب الفئة"), ("/shop", "View All Categories", "عرض جميع الفئات"))}
            <div class="afk_cats_row afk_carousel">{cats_html}</div>
        </div>
    </section>
    <section class="afk_collections" data-name="Collections">
        <div class="container"><div class="afk_collections_row">{col_html}</div></div>
    </section>
    {products_block(T)}
    <section class="afk_section afk_rooms" data-name="Shop by room">
        <div class="container">
            {title_row(T, ("Shop by Room", "تسوّق حسب الغرفة"), ("/shop", "View All", "عرض الكل"))}
            <div class="afk_rooms_row afk_carousel">{rooms_html}</div>
        </div>
    </section>{news}
"""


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
    return write_arch(key, arch_with(body_en), arch_with(body_ar))


if REWRITE_PAGES:
    write_page_view("website.homepage", *bilingual(home))
    log("homepage written")

# 6. Footer --------------------------------------------------------------------------
def footer(T):
    def col(key, title, links):
        items = "".join(f'<li><a href="{u}">{esc(T(en, ar))}</a></li>' for u, en, ar in links)
        return f"""<div class="col-lg-4 afk_f_col">
                        <button type="button" class="afk_f_head" data-bs-toggle="collapse" data-bs-target="#afk_f_{key}" aria-expanded="false">
                            <span>{esc(T(*title))}</span>{svg(ICON["chevron"])}
                        </button>
                        <ul id="afk_f_{key}" class="afk_f_list collapse d-lg-block">{items}</ul>
                    </div>"""
    social = "".join(f'<a href="{url}" target="_blank" aria-label="{name}"><i class="oi" data-icon="oi_{name}"></i></a>'
                     for name, url in SOCIAL.items())
    accept = (f'<div class="afk_f_accept"><span>{esc(T("We Accept", "نقبل الدفع عبر"))}</span>'
              f'<img src="{IMG}/payments.png" alt="KNET, Visa, Mastercard, Apple Pay" loading="lazy"/></div>')
    return f"""<section class="afk_footer" data-name="Footer">
        <div class="container">
            <div class="row align-items-start gy-3">
                <div class="col-lg-3 d-none d-lg-block">
                    <img src="/web/image/website/{website.id}/logo" class="afk_f_logo" alt="Afkary"/>
                    <p class="afk_f_tagline">{T("Home, Décor and More<br/>for Modern Living in Kuwait.", "منزل وديكور والمزيد<br/>لأسلوب حياة عصري في الكويت.")}</p>
                    <div class="afk_f_social">{social}</div>
                </div>
                <div class="col-lg-6 afk_f_links">
                    <div class="row gx-lg-4 px-lg-3">
                        {col("shop", ("Shop", "تسوّق"), [("/shop", "All Categories", "جميع الفئات"), (NEW_IN_URL, "New Arrivals", "وصل حديثاً"),
                            ("/shop?order=website_sequence+asc", "Best Sellers", "الأكثر مبيعاً"), (cat_url("cat_seasonal"), "Seasonal Collections", "تشكيلات المواسم"),
                            (OFFERS_URL, "Offers", "العروض")])}
                        {col("service", ("Customer Service", "خدمة العملاء"), [("/contactus", "Contact Us", "اتصل بنا"),
                            ("/delivery", "Delivery Information", "معلومات التوصيل"), ("/returns", "Return & Exchange", "الإرجاع والاستبدال"),
                            ("/faq", "FAQs", "الأسئلة الشائعة")])}
                        {col("about", ("About Afkary", "عن أفكاري"), [("/stores", "Our Stores", "معارضنا"),
                            ("/about-us", "About Afkary", "عن أفكاري"), ("/privacy", "Privacy Policy", "سياسة الخصوصية"),
                            ("/terms", "Terms & Conditions", "الشروط والأحكام")])}
                    </div>
                </div>
                <div class="col-lg-3">
                    <div class="afk_f_contact">
                        <a href="{WHATSAPP_LINK}" target="_blank"><span class="afk_f_wa"><i class="oi" data-icon="oi_whatsapp"></i></span>
                            <span>{esc(T("Chat on WhatsApp", "تواصل عبر واتساب"))}<br/><strong class="o_force_ltr">{WHATSAPP_DISPLAY}</strong></span></a>
                        <a href="/stores">{svg(ICON["pin"])}<span>{T("Store Locations<br/>in Kuwait", "مواقع معارضنا<br/>في الكويت")}</span></a>
                    </div>
                </div>
            </div>
            <div class="afk_f_bottom">
                <div class="afk_f_follow d-lg-none"><span>{esc(T("Follow Us", "تابعنا"))}</span><div class="afk_f_social">{social}</div></div>
                {accept}
            </div>
        </div>
    </section>"""


if REWRITE_PAGES:
    footer_view = website_view("website.template_footer_links")
    tree = etree.fromstring(footer_view.arch_db)
    footer_div = tree.xpath("//div[@id='footer']")[0]

    def footer_arch(body):
        for child in list(footer_div):
            footer_div.remove(child)
        footer_div.append(etree.fromstring(body))
        return etree.tostring(tree, encoding="unicode")
    f_en, f_ar = bilingual(footer)
    write_arch("website.template_footer_links", footer_arch(f_en), footer_arch(f_ar))

    copy_view = website_view("website.footer_copyright_company_name")
    tree = etree.fromstring(copy_view.arch_db)
    span = tree.xpath("//span[contains(@class,'o_footer_copyright_name')]")[0]

    def copyright_arch(T):
        for child in list(span):
            span.remove(child)
        span.text = None
        span.append(etree.fromstring(f'<span>© {YEAR} {esc(T("Afkary, Kuwait. All rights reserved.", "أفكاري، الكويت. جميع الحقوق محفوظة."))}</span>'))
        return etree.tostring(tree, encoding="unicode")
    write_arch("website.footer_copyright_company_name", *bilingual(copyright_arch))
    log("footer written")

env.registry._signal_changes(env.cr, ["default", "templates", "routing", "assets"])
env.cr.commit()
log("done")
