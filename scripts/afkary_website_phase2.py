"""Afkary website redesign, Phase 2 (catalogue structure), with sample data.

Run inside an Odoo shell (after Phase 1):
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase2.py

Creates, in English and Arabic:
  1. the eCommerce category tree (7 departments, 33 sub-categories) with intro
     text and SEO descriptions on each department;
  2. product tags for rooms and occasions (shown to customers);
  3. attributes: Colour (swatches), Size (pills), Material (filter only);
  4. ribbons: New (automatic, 30 days), Offer (automatic when on sale),
     Best seller (manual), Sold out (automatic);
  5. SAMPLE_PRODUCTS=True: 16 sample products so the shop can be reviewed.
     They all carry the hidden tag "Sample data": delete them with
     Products > filter Tags = Sample data > Delete, before launch.

Records get external ids under the pseudo-module "__afkary__", so running the
script again updates them instead of creating duplicates. Staff can rename or
reorder anything afterwards in the back office.
"""

SAMPLE_PRODUCTS = True
CLEAN_DEMO = True        # scratch DB only: hide demo attributes, drop the Phase 1 test product

AR = "ar_001"

# (xmlid, English, Arabic, intro EN, intro AR, [(xmlid, English, Arabic), ...])
CATEGORIES = [
    ("cat_home_decor", "Home Décor", "ديكور المنزل",
     "Vases, candles, cushions and wall pieces in calm, natural tones.",
     "مزهريات وشموع ووسائد وقطع جدارية بألوان هادئة وطبيعية.",
     [("cat_vases", "Vases & Vessels", "المزهريات والأواني"),
      ("cat_candles", "Candles & Scents", "الشموع والمعطرات"),
      ("cat_frames", "Frames & Mirrors", "البراويز والمرايا"),
      ("cat_cushions", "Cushions & Throws", "الوسائد والبطانيات"),
      ("cat_baskets", "Baskets & Storage", "السلال والتخزين"),
      ("cat_wall", "Wall Décor", "ديكور الجدران")]),
    ("cat_kitchen", "Kitchen & Dining", "المطبخ والمائدة",
     "Serveware, dinnerware and storage for everyday meals and gatherings.",
     "أواني تقديم وأطباق وحافظات للوجبات اليومية والعزائم.",
     [("cat_serveware", "Serveware", "أواني التقديم"),
      ("cat_dinnerware", "Dinnerware", "أطقم الطعام"),
      ("cat_glassware", "Glassware", "الأكواب والزجاجيات"),
      ("cat_food_storage", "Food Storage", "حافظات الطعام"),
      ("cat_cookware", "Cookware", "أواني الطبخ"),
      ("cat_tea_coffee", "Tea & Coffee", "الشاي والقهوة")]),
    ("cat_household", "Household", "مستلزمات المنزل",
     "Practical essentials that keep the home organised and fresh.",
     "مستلزمات عملية تحافظ على ترتيب البيت ونظافته.",
     [("cat_bathroom", "Bathroom Essentials", "مستلزمات الحمّام"),
      ("cat_laundry", "Laundry & Cleaning", "الغسيل والتنظيف"),
      ("cat_organisation", "Organisation", "التنظيم والترتيب"),
      ("cat_bedding", "Bedding & Towels", "المفارش والمناشف")]),
    ("cat_gifts", "Gifts & Accessories", "الهدايا والإكسسوارات",
     "Thoughtful gifts for every occasion, ready to wrap.",
     "هدايا مميزة لكل مناسبة، جاهزة للتغليف.",
     [("cat_gift_sets", "Gift Sets", "أطقم الهدايا"),
      ("cat_gifts_her", "Gifts for Her", "هدايا لها"),
      ("cat_gifts_him", "Gifts for Him", "هدايا له"),
      ("cat_gift_wrap", "Gift Wrap & Cards", "تغليف الهدايا والبطاقات")]),
    ("cat_kids", "Kids & Toys", "الأطفال والألعاب",
     "Toys, games and room accessories for little ones.",
     "ألعاب وإكسسوارات لغرف الصغار.",
     [("cat_toys", "Toys & Games", "الألعاب"),
      ("cat_kids_room", "Kids' Room", "غرفة الأطفال"),
      ("cat_lunch", "Lunchboxes & Bottles", "حافظات الطعام والقوارير"),
      ("cat_baby", "Baby", "الرضّع")]),
    ("cat_seasonal", "Seasonal", "المواسم",
     "Collections for Ramadan, Eid, Girgian, National Day and the seasons.",
     "تشكيلات رمضان والعيد والقرقيعان والعيد الوطني ومواسم السنة.",
     [("cat_ramadan", "Ramadan & Eid", "رمضان والعيد"),
      ("cat_girgian", "Girgian", "القرقيعان"),
      ("cat_national_day", "National Day", "العيد الوطني"),
      ("cat_winter", "Winter", "الشتاء"),
      ("cat_summer", "Summer", "الصيف"),
      ("cat_back_school", "Back to School", "العودة إلى المدارس")]),
    ("cat_lifestyle", "Lifestyle", "أسلوب الحياة",
     "Travel, desk and personal accessories for modern living.",
     "إكسسوارات السفر والمكتب والاستخدام الشخصي.",
     [("cat_travel", "Travel", "السفر"),
      ("cat_stationery", "Stationery & Desk", "القرطاسية والمكتب"),
      ("cat_personal", "Personal Accessories", "الإكسسوارات الشخصية")]),
]

TAGS = [  # (xmlid, English, Arabic, visible to customers)
    ("tag_living", "Living room", "غرفة المعيشة", True),
    ("tag_kitchen", "Kitchen", "المطبخ", True),
    ("tag_bedroom", "Bedroom", "غرفة النوم", True),
    ("tag_bathroom", "Bathroom", "الحمّام", True),
    ("tag_outdoor", "Outdoor & diwaniya", "الخارجية والديوانية", True),
    ("tag_ramadan", "Ramadan", "رمضان", True),
    ("tag_eid", "Eid", "العيد", True),
    ("tag_girgian", "Girgian", "القرقيعان", True),
    ("tag_national", "National Day", "العيد الوطني", True),
    ("tag_under10", "Gifts under 10 KD", "هدايا بأقل من 10 د.ك", True),
    ("tag_sample", "Sample data", "بيانات تجريبية", False),
]

# (xmlid, English, Arabic, display_type, create_variant, values[(xmlid, EN, AR, html_color)])
ATTRIBUTES = [
    ("attr_colour", "Colour", "اللون", "color", "always", [
        ("val_sand", "Sand", "رملي", "#D8C7AE"),
        ("val_ivory", "Ivory", "عاجي", "#F3EEE6"),
        ("val_olive", "Olive", "زيتوني", "#7C826B"),
        ("val_charcoal", "Charcoal", "فحمي", "#262626"),
        ("val_white", "White", "أبيض", "#FFFFFF"),
        ("val_clear", "Clear glass", "زجاج شفاف", "#E8EEF0"),
        ("val_natural", "Natural", "طبيعي", "#C8A27A"),
    ]),
    ("attr_size", "Size", "المقاس", "pills", "always", [
        ("val_small", "Small", "صغير", False),
        ("val_medium", "Medium", "وسط", False),
        ("val_large", "Large", "كبير", False),
    ]),
    ("attr_material", "Material", "الخامة", "radio", "no_variant", [
        ("val_ceramic", "Ceramic", "سيراميك", False),
        ("val_glass", "Glass", "زجاج", False),
        ("val_stoneware", "Stoneware", "فخار حجري", False),
        ("val_cotton", "Cotton", "قطن", False),
        ("val_linen", "Linen", "كتان", False),
        ("val_wood", "Wood", "خشب", False),
        ("val_bamboo", "Bamboo", "خيزران", False),
        ("val_metal", "Metal", "معدن", False),
    ]),
]

# Ribbons: Odoo allows one ribbon per automatic rule, so the existing ones are
# restyled when found (matched by rule), otherwise created.
RIBBONS = [  # (xmlid, English, Arabic, bg, text, assign, sequence: the first rule that applies wins)
    ("ribbon_new", "New", "جديد", "#262626", "#FAF8F5", "new", 20),
    ("ribbon_offer", "Offer", "عرض", "#9A4B32", "#FAF8F5", "sale", 10),
    ("ribbon_best", "Best seller", "الأكثر مبيعاً", "#5B6150", "#FAF8F5", "manual", 30),
    ("ribbon_sold_out", "Sold out", "نفدت الكمية", "#6B645C", "#FAF8F5", "out_of_stock", 40),
]

# Sample products: (xmlid, EN, AR, price, compare price or 0, category, tags, ribbon,
#                   material, variants {attr: [(value, price extra)]}, EN line, AR line)
SAMPLES = [
    ("p_vase", "Ribbed ceramic vase", "مزهرية سيراميك مضلّعة", 3.250, 0, "cat_vases", ["tag_living"], "ribbon_best", "val_ceramic",
     {"attr_colour": [("val_sand", 0), ("val_ivory", 0), ("val_olive", 0)],
      "attr_size": [("val_small", 0), ("val_medium", 1.5), ("val_large", 3.25)]},
     "Hand-finished ceramic with a soft ribbed texture and matte glaze.", "سيراميك بلمسة يدوية وملمس مضلّع وطلاء غير لامع."),
    ("p_bottle_vase", "Tall glass bottle vase", "مزهرية زجاجية طويلة", 6.250, 0, "cat_vases", ["tag_living", "tag_bedroom"], False, "val_glass", {},
     "Mouth-blown glass in a slim bottle shape.", "زجاج منفوخ يدوياً بشكل قارورة نحيفة."),
    ("p_pampas", "Dried pampas bunch", "باقة عشب البامباس المجفف", 2.250, 0, "cat_vases", ["tag_living", "tag_under10"], False, False, {},
     "Natural dried stems, about 70 cm.", "سيقان طبيعية مجففة بطول 70 سم تقريباً."),
    ("p_candle", "Scented candle, oud & amber", "شمعة معطّرة، عود وعنبر", 5.900, 0, "cat_candles", ["tag_living", "tag_ramadan", "tag_under10"], "ribbon_best", False, {},
     "Soy wax candle in a stone jar, around 45 hours of burn time.", "شمعة من شمع الصويا في وعاء حجري، تدوم نحو 45 ساعة."),
    ("p_cushion", "Linen-blend cushion cover 45×45", "غطاء وسادة من مزيج الكتان 45×45", 3.250, 0, "cat_cushions", ["tag_living", "tag_bedroom"], False, "val_linen",
     {"attr_colour": [("val_sand", 0), ("val_olive", 0), ("val_charcoal", 0)]},
     "Washed linen blend with a hidden zip.", "مزيج كتان مغسول بسحّاب مخفي."),
    ("p_basket", "Woven seagrass basket", "سلة منسوجة من عشب البحر", 6.500, 0, "cat_baskets", ["tag_living", "tag_bathroom"], False, False,
     {"attr_size": [("val_small", 0), ("val_medium", 2), ("val_large", 4)]},
     "Hand-woven seagrass for throws, toys or laundry.", "منسوجة يدوياً للبطانيات أو الألعاب أو الغسيل."),
    ("p_serving_tray", "Oak serving tray", "صينية تقديم من خشب البلوط", 8.900, 11.500, "cat_serveware", ["tag_kitchen", "tag_ramadan", "tag_eid"], False, "val_wood", {},
     "Solid oak tray with handles, 45 × 30 cm.", "صينية من خشب البلوط الصلب بمقابض، 45 × 30 سم."),
    ("p_plates", "Stoneware dinner plates, set of 4", "طقم أطباق عشاء حجرية، 4 قطع", 9.500, 0, "cat_dinnerware", ["tag_kitchen"], False, "val_stoneware",
     {"attr_colour": [("val_ivory", 0), ("val_sand", 0)]},
     "Reactive glaze, dishwasher safe, 27 cm.", "طلاء متفاعل، آمنة في غسالة الصحون، 27 سم."),
    ("p_jar", "Glass storage jar with bamboo lid", "برطمان زجاجي بغطاء خيزران", 1.250, 0, "cat_food_storage", ["tag_kitchen", "tag_under10"], "ribbon_best", "val_glass",
     {"attr_size": [("val_small", 0), ("val_medium", 0.5), ("val_large", 1)]},
     "Airtight jar for dates, nuts and dry goods.", "برطمان محكم للتمر والمكسرات والمواد الجافة."),
    ("p_dallah", "Brass-finish dallah", "دلّة بلمسة نحاسية", 7.750, 0, "cat_tea_coffee", ["tag_kitchen", "tag_ramadan", "tag_eid", "tag_outdoor"], False, "val_metal", {},
     "Traditional Arabic coffee pot, 1 litre.", "دلّة قهوة عربية تقليدية، 1 لتر."),
    ("p_towel", "Cotton waffle bath towel", "منشفة استحمام قطنية", 4.250, 0, "cat_bedding", ["tag_bathroom"], False, "val_cotton",
     {"attr_colour": [("val_white", 0), ("val_sand", 0), ("val_olive", 0)]},
     "Lightweight waffle weave that dries quickly.", "نسيج خفيف يجف بسرعة."),
    ("p_organiser", "Bamboo drawer organiser", "منظّم أدراج من الخيزران", 3.900, 0, "cat_organisation", ["tag_kitchen", "tag_bedroom"], False, "val_bamboo", {},
     "Expandable organiser for cutlery or desk drawers.", "منظّم قابل للتمديد لأدراج الملاعق أو المكتب."),
    ("p_gift_set", "Home fragrance gift set", "طقم هدية معطرات المنزل", 12.500, 0, "cat_gift_sets", ["tag_eid", "tag_ramadan"], False, False, {},
     "Candle, diffuser and room spray in a gift box.", "شمعة وفوّاحة وبخاخ للغرف في علبة هدية."),
    ("p_girgian_bag", "Girgian treat bag", "كيس القرقيعان", 0.750, 0, "cat_girgian", ["tag_girgian", "tag_under10"], False, "val_cotton", {},
     "Reusable cotton bag for Girgian night.", "كيس قطني قابل لإعادة الاستخدام لليلة القرقيعان."),
    ("p_stacking", "Wooden stacking rainbow", "قوس قزح خشبي للتركيب", 3.900, 4.900, "cat_toys", ["tag_under10"], False, "val_wood", {},
     "Seven painted arches, ages 1+.", "سبعة أقواس ملوّنة، من عمر سنة."),
    ("p_lunchbox", "Bento lunchbox", "علبة غداء بنتو", 4.500, 0, "cat_lunch", [], False, False,
     {"attr_colour": [("val_olive", 0), ("val_sand", 0)]},
     "Three compartments, leak-proof lid.", "ثلاث حجرات وغطاء مانع للتسرب."),
]
# Cross-sell and up-sell on the sample vase: Complete the look / You may also like
ACCESSORIES = {"p_vase": ["p_pampas", "p_candle", "p_cushion"]}
ALTERNATIVES = {"p_vase": ["p_bottle_vase"]}

# ---------------------------------------------------------------------------
MODULE = "__afkary__"
IMD = env["ir.model.data"]


def log(msg):
    print(f"[phase2] {msg}")


def html_terms(field, value):
    """The translatable phrases of an HTML value, in order."""
    terms = []
    field.translate(lambda term: terms.append(term) or term, value)
    return terms


def ensure(xmlid, model, vals, ar=None):
    """Create or update the record behind __afkary__.<xmlid>; ar = Arabic values."""
    rec = env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False)
    if rec:
        rec.write(vals)
    else:
        rec = env[model].create(vals)
        IMD.create({"module": MODULE, "name": xmlid, "model": model, "res_id": rec.id, "noupdate": True})
    if ar:
        # Rich-text (HTML) fields are translated phrase by phrase: writing them
        # in Arabic directly would replace the English text too.
        html = {f: v for f, v in ar.items() if callable(rec._fields[f].translate)}
        plain = {f: v for f, v in ar.items() if f not in html}
        if plain:
            rec.with_context(lang=AR).write(plain)
        for field, ar_html in html.items():
            terms = dict(zip(html_terms(rec._fields[field], vals[field]),
                             html_terms(rec._fields[field], ar_html)))
            rec.update_field_translations(field, {AR: terms})
    return rec


def ref(xmlid):
    return env.ref(f"{MODULE}.{xmlid}")


if CLEAN_DEMO:
    test = env["product.template"].search([("name", "=", "Ribbed ceramic vase (sample)")])
    test_cats = test.public_categ_ids.filtered(lambda c: not c.get_external_id().get(c.id))
    test.unlink()
    test_cats.unlink()
    demo_attrs = env["product.attribute"].search([]).filtered(
        lambda a: not (a.get_external_id().get(a.id) or "").startswith(MODULE))
    demo_attrs.write({"visibility": "hidden"})
    log(f"hid {len(demo_attrs)} demo attributes from shop filters")
    # Demo ribbon left over after the restyle (a manual "Sold out" duplicate).
    ours = IMD.search([("module", "=", MODULE), ("model", "=", "product.ribbon")]).mapped("res_id")
    leftover = env["product.ribbon"].search([("id", "not in", ours), ("assign", "=", "manual")])
    if ours and leftover:
        env["product.template"].with_context(active_test=False).search(
            [("website_ribbon_id", "in", leftover.ids)]).website_ribbon_id = False
        leftover.unlink()
        log(f"removed {len(leftover)} demo ribbon(s)")

# 1. Categories ------------------------------------------------------------------
for seq, (xid, en, ar, intro_en, intro_ar, children) in enumerate(CATEGORIES, start=1):
    parent = ensure(xid, "product.public.category", {
        "name": en, "sequence": seq * 10, "parent_id": False,
        "website_description": f"<p>{intro_en}</p>",
        "website_meta_description": f"{intro_en} Delivery across Kuwait. Shop {en} at Afkary.",
    }, ar={
        "name": ar,
        "website_description": f"<p>{intro_ar}</p>",
        "website_meta_description": f"{intro_ar} توصيل لجميع مناطق الكويت. تسوّق {ar} من أفكاري.",
    })
    for cseq, (cxid, cen, car) in enumerate(children, start=1):
        ensure(cxid, "product.public.category",
               {"name": cen, "parent_id": parent.id, "sequence": cseq * 10}, ar={"name": car})
log(f"categories: {len(CATEGORIES)} departments, {sum(len(c[5]) for c in CATEGORIES)} sub-categories")

# 2. Tags -----------------------------------------------------------------------
for seq, (xid, en, ar, visible) in enumerate(TAGS, start=1):
    ensure(xid, "product.tag", {"name": en, "sequence": seq, "visible_to_customers": visible}, ar={"name": ar})
log(f"tags: {len(TAGS)}")

# 3. Attributes -----------------------------------------------------------------
for seq, (xid, en, ar, display, create_variant, values) in enumerate(ATTRIBUTES, start=1):
    vals = {"name": en, "display_type": display, "visibility": "visible", "sequence": seq}
    attr = env.ref(f"{MODULE}.{xid}", raise_if_not_found=False)
    if not attr:
        vals["create_variant"] = create_variant  # cannot change once used
    attr = ensure(xid, "product.attribute", vals, ar={"name": ar})
    for vseq, (vxid, ven, var, color) in enumerate(values, start=1):
        ensure(vxid, "product.attribute.value",
               {"name": ven, "attribute_id": attr.id, "sequence": vseq, "html_color": color or False},
               ar={"name": var})
log(f"attributes: {', '.join(a[1] for a in ATTRIBUTES)}")

# 4. Ribbons --------------------------------------------------------------------
Ribbon = env["product.ribbon"]
for xid, en, ar, bg, fg, assign, seq in RIBBONS:
    vals = {"name": en, "bg_color": bg, "text_color": fg, "assign": assign,
            "style": "tag", "position": "left", "sequence": seq}
    if assign == "new":
        vals["new_period"] = 30
    if not env.ref(f"{MODULE}.{xid}", raise_if_not_found=False) and assign != "manual":
        existing = Ribbon.search([("assign", "=", assign)], limit=1)
        if not existing and assign == "new":
            existing = Ribbon.search([("name", "=ilike", "new%")], limit=1)
        if not existing and assign == "sale":
            existing = Ribbon.search([("name", "=ilike", "sale")], limit=1)
        if existing:   # adopt the existing ribbon instead of duplicating its rule
            IMD.create({"module": MODULE, "name": xid, "model": "product.ribbon",
                        "res_id": existing.id, "noupdate": True})
    ensure(xid, "product.ribbon", vals, ar={"name": ar})
log("ribbons: New (auto, 30 days), Offer (auto on sale), Best seller, Sold out (auto)")

# Struck-through "was" prices (Website settings > Comparison Price), used by Offer.
if not env.user.has_group("website_sale.group_product_price_comparison"):
    env["res.config.settings"].create({"group_product_price_comparison": True}).execute()
    log("enabled comparison prices")

# 5. Sample products ------------------------------------------------------------
if SAMPLE_PRODUCTS:
    for seq, (xid, en, ar, price, compare, cat, tags, ribbon, material, variants, line_en, line_ar) in enumerate(SAMPLES, start=1):
        vals = {
            "name": en,
            "list_price": price,
            "compare_list_price": compare or 0.0,
            "type": "consu",
            "is_published": True,
            "website_sequence": seq * 10,
            "public_categ_ids": [(6, 0, ref(cat).ids)],
            "product_tag_ids": [(6, 0, [ref(t).id for t in tags + ["tag_sample"]])],
            "website_ribbon_id": ref(ribbon).id if ribbon else False,
            "description_ecommerce": f"<p>{line_en}</p>",
        }
        tmpl = env.ref(f"{MODULE}.{xid}", raise_if_not_found=False)
        if not tmpl:
            lines = [(0, 0, {"attribute_id": ref(a).id, "value_ids": [(6, 0, [ref(v).id for v, _ in vs])]})
                     for a, vs in variants.items()]
            if material:
                lines.append((0, 0, {"attribute_id": ref("attr_material").id,
                                     "value_ids": [(6, 0, ref(material).ids)]}))
            vals["attribute_line_ids"] = lines
        tmpl = ensure(xid, "product.template", vals,
                      ar={"name": ar, "description_ecommerce": f"<p>{line_ar}</p>"})
        for a, vs in variants.items():
            for v, extra in vs:
                ptav = tmpl.attribute_line_ids.product_template_value_ids.filtered(
                    lambda p: p.product_attribute_value_id == ref(v))
                ptav.price_extra = extra
    for xid, accs in ACCESSORIES.items():
        ref(xid).accessory_product_ids = [(6, 0, [ref(a).product_variant_id.id for a in accs])]
    for xid, alts in ALTERNATIVES.items():
        ref(xid).alternative_product_ids = [(6, 0, [ref(a).id for a in alts])]
    log(f"sample products: {len(SAMPLES)} (tag 'Sample data')")

env.cr.commit()
log("done")
