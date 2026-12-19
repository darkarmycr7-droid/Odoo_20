"""Afkary website redesign, Phase 3 (Kuwait checkout: addresses, delivery, payment).

Run inside an Odoo shell (after Phases 1 and 2):
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase3.py

  1. Kuwait addresses: governorate required, no postcode, Area chosen from a
     list (res.city, "Enforce Cities"). The area list below is a starting point:
     check it against your delivery map before launch.
  2. Delivery methods per governorate zone, fixed fee, free above a threshold,
     cash on delivery allowed. FEES ARE PLACEHOLDERS: set your real prices.
  3. Cash on Delivery payment published for the Afkary company.
  4. Checkout: guest checkout, terms checkbox, abandoned-cart emails.
  5. CLEAN_DEMO: unpublish Odoo's demo delivery methods; TEST_PAYMENTS: publish
     the Demo payment provider (fake payments) so checkout can be tested.
"""

FREE_DELIVERY_OVER = 15.0      # KD, placeholder: matches the announcement bar
CLEAN_DEMO = True              # scratch DB only
TEST_PAYMENTS = True           # scratch DB only: never on a real database
AR = "ar_001"
MODULE = "__afkary__"

# Delivery zones: (xmlid, EN, AR, fee KD, governorate codes, sequence)
ZONES = [
    ("carrier_central", "Delivery: Capital, Hawalli, Farwaniya", "توصيل: العاصمة وحولي والفروانية", 1.0, ["KW-KU", "KW-HA", "KW-FA"], 10),
    ("carrier_south", "Delivery: Mubarak Al-Kabeer, Ahmadi", "توصيل: مبارك الكبير والأحمدي", 1.5, ["KW-MU", "KW-AH"], 20),
    ("carrier_jahra", "Delivery: Jahra", "توصيل: الجهراء", 2.0, ["KW-JA"], 30),
]

# Areas by governorate code: (English, Arabic)
AREAS = {
    "KW-KU": [  # Al Asimah (Capital)
        ("Kuwait City", "مدينة الكويت"), ("Sharq", "شرق"), ("Mirqab", "المرقاب"), ("Qibla", "القبلة"),
        ("Dasman", "دسمان"), ("Bneid Al-Gar", "بنيد القار"), ("Dasma", "الدسمة"), ("Daiya", "الدعية"),
        ("Abdullah Al-Salem", "ضاحية عبدالله السالم"), ("Shamiya", "الشامية"), ("Shuwaikh", "الشويخ"),
        ("Shuwaikh Industrial", "الشويخ الصناعية"), ("Kaifan", "كيفان"), ("Khaldiya", "الخالدية"),
        ("Adailiya", "العديلية"), ("Rawda", "الروضة"), ("Qadsiya", "القادسية"), ("Mansouriya", "المنصورية"),
        ("Faiha", "الفيحاء"), ("Nuzha", "النزهة"), ("Yarmouk", "اليرموك"), ("Qurtuba", "قرطبة"),
        ("Surra", "السرة"), ("Sulaibikhat", "الصليبيخات"), ("Doha", "الدوحة"), ("Granada", "غرناطة"),
        ("Jaber Al-Ahmad", "جابر الأحمد"), ("Nahdha", "النهضة"), ("Shuwaikh Residential", "الشويخ السكنية"),
    ],
    "KW-HA": [  # Hawalli
        ("Hawalli", "حولي"), ("Salmiya", "السالمية"), ("Jabriya", "الجابرية"), ("Rumaithiya", "الرميثية"),
        ("Salwa", "سلوى"), ("Mishref", "مشرف"), ("Bayan", "بيان"), ("Shaab", "الشعب"),
        ("Shuhada", "الشهداء"), ("Hittin", "حطين"), ("Salam", "السلام"), ("Zahra", "الزهراء"),
        ("Siddiq", "الصديق"), ("Mubarak Al-Abdullah", "مبارك العبدالله"), ("Bidaa", "البدع"),
    ],
    "KW-FA": [  # Farwaniya
        ("Farwaniya", "الفروانية"), ("Khaitan", "خيطان"), ("Jleeb Al-Shuyoukh", "جليب الشيوخ"),
        ("Abraq Khaitan", "أبرق خيطان"), ("Ardiya", "العارضية"), ("Ardiya Industrial", "العارضية الحرفية"),
        ("Rabiya", "الرابية"), ("Rehab", "الرحاب"), ("Andalous", "الأندلس"), ("Omariya", "العمرية"),
        ("Ishbiliya", "إشبيلية"), ("Firdous", "الفردوس"), ("Sabah Al-Nasser", "صباح الناصر"),
        ("Riggae", "الرقعي"), ("Abdullah Al-Mubarak", "عبدالله المبارك"), ("Dhajeej", "الضجيج"),
        ("Rai", "الري"), ("West Abdullah Al-Mubarak", "غرب عبدالله المبارك"),
    ],
    "KW-MU": [  # Mubarak Al-Kabeer
        ("Mubarak Al-Kabeer", "مبارك الكبير"), ("Adan", "العدان"), ("Qurain", "القرين"),
        ("Qusour", "القصور"), ("Sabah Al-Salem", "صباح السالم"), ("Messila", "المسيلة"),
        ("Abu Fatira", "أبو فطيرة"), ("Abu Al-Hasaniya", "أبو الحصانية"), ("Fnaitees", "الفنيطيس"),
        ("Wista", "وسطي"), ("Sabhan Industrial", "صبحان الصناعية"),
    ],
    "KW-AH": [  # Ahmadi
        ("Ahmadi", "الأحمدي"), ("Fahaheel", "الفحيحيل"), ("Mangaf", "المنقف"), ("Abu Halifa", "أبو حليفة"),
        ("Fintas", "الفنطاس"), ("Mahboula", "المهبولة"), ("Egaila", "العقيلة"), ("Riqqa", "الرقة"),
        ("Hadiya", "هدية"), ("Sabahiya", "الصباحية"), ("Dhaher", "الظهر"), ("Jaber Al-Ali", "جابر العلي"),
        ("Fahad Al-Ahmad", "فهد الأحمد"), ("Sabah Al-Ahmad", "صباح الأحمد"), ("Sabah Al-Ahmad Sea City", "مدينة صباح الأحمد البحرية"),
        ("Ali Sabah Al-Salem", "علي صباح السالم"), ("Wafra", "الوفرة"), ("Khairan", "الخيران"),
        ("Zour", "الزور"), ("Shuaiba", "الشعيبة"), ("Mina Abdullah", "ميناء عبدالله"), ("Julaia", "الجليعة"),
        ("Bnaider", "بنيدر"),
    ],
    "KW-JA": [  # Jahra
        ("Jahra", "الجهراء"), ("Saad Al-Abdullah", "سعد العبدالله"), ("Naseem", "النسيم"), ("Oyoun", "العيون"),
        ("Qasr", "القصر"), ("Waha", "الواحة"), ("Taima", "تيماء"), ("Sulaibiya", "الصليبية"),
        ("Amghara", "أمغرة"), ("Kabd", "كبد"), ("Abdali", "العبدلي"), ("Subiya", "الصبية"),
        ("Mutlaa", "المطلاع"), ("Jahra Industrial", "الجهراء الصناعية"),
    ],
}

# ---------------------------------------------------------------------------
IMD = env["ir.model.data"]
website = env["website"].browse(1)
company = website.company_id
kw = env.ref("base.kw")


def log(msg):
    print(f"[phase3] {msg}")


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


def slug(text):
    return "".join(c if c.isalnum() else "_" for c in text.lower()).strip("_")


# 1. Kuwait addresses -------------------------------------------------------------
kw.write({"state_required": True, "zip_applicability": "not_applicable", "enforce_cities": True})
states = {s.code: s for s in env["res.country.state"].search([("country_id", "=", kw.id)])}
count = 0
for code, areas in AREAS.items():
    for en, ar in areas:
        ensure(f"area_{slug(code)}_{slug(en)}", "res.city",
               {"name": en, "country_id": kw.id, "state_id": states[code].id}, ar={"name": ar})
        count += 1
log(f"Kuwait: governorate required, no postcode, {count} areas in 6 governorates")
# Guests start on Kuwait (default country = GeoIP, else the website's public user).
website.user_id.partner_id.sudo().country_id = kw

# 2. Delivery methods -------------------------------------------------------------
# Delivery days for the estimated delivery date (placeholder: Saturday to Thursday).
calendar = ensure("calendar_delivery", "resource.calendar", {
    "name": "Afkary delivery days (Sat–Thu)",
    "company_id": company.id,
    "attendance_ids": [(5, 0, 0)] + [
        (0, 0, {"dayofweek": dow, "hour_from": 9.0, "hour_to": 21.0})
        for dow in ["5", "6", "0", "1",  # Saturday to Thursday
                    "2", "3"]
    ],
})
for xid, en, ar, fee, codes, seq in ZONES:
    # One service product per zone: a carrier's fixed fee is stored as its
    # product's sale price, so zones sharing a product would share one fee.
    product = ensure(f"product_{xid}", "product.product", {
        "name": en, "type": "service", "sale_ok": False, "purchase_ok": False,
        "invoice_policy": "order", "company_id": company.id,
    }, ar={"name": ar})
    carrier = ensure(xid, "delivery.carrier", {
        "name": en,
        "delivery_type": "fixed",
        "fixed_price": fee,
        "free_over": True,
        "amount": FREE_DELIVERY_OVER,
        "product_id": product.id,
        "company_id": company.id,
        "website_id": website.id,
        "country_ids": [(6, 0, kw.ids)],
        "state_ids": [(6, 0, [states[c].id for c in codes])],
        "is_published": True,
        "sequence": seq,
        # Estimated delivery date shown at checkout: [placeholder] next day, up to 1 more.
        "enable_delivery_estimate": True,
        "delivery_estimate_lead_days": 1,
        "delivery_estimate_range_days": 1,
        "delivery_calendar_id": calendar.id,
    }, ar={"name": ar})
    # Separate write: Odoo switches cash on delivery off whenever delivery_type is written.
    carrier.allow_cash_on_delivery = True
old_shared = env.ref(f"{MODULE}.product_delivery", raise_if_not_found=False)
if old_shared and old_shared.active:   # left by the first version of this script
    old_shared.active = False
log(f"delivery zones: {', '.join(f'{z[1].split(': ')[1]} {z[3]:.3f} KD' for z in ZONES)}; free over {FREE_DELIVERY_OVER:.3f} KD")
if CLEAN_DEMO:
    ours = IMD.search([("module", "=", MODULE), ("model", "=", "delivery.carrier")]).mapped("res_id")
    demo = env["delivery.carrier"].search([("id", "not in", ours), ("is_published", "=", True)])
    demo.is_published = False
    log(f"unpublished {len(demo)} demo delivery method(s)")

# 3. Payments ----------------------------------------------------------------------
Provider = env["payment.provider"]
cod = Provider.search([("custom_mode", "=", "cash_on_delivery"), ("company_id", "=", company.id)], limit=1)
cod.with_context(lang="en_US").write({
    "is_published": True, "sequence": 30,
    "pending_msg": "<p>Please pay by cash or KNET card on delivery.</p>",
})
cod.update_field_translations("pending_msg", {AR: {
    "Please pay by cash or KNET card on delivery.": "يرجى الدفع نقداً أو ببطاقة كي نت عند الاستلام."}})
cod.with_context(lang=AR).name = "الدفع عند الاستلام"
log("Cash on Delivery published (only offered with delivery methods that allow it)")
if TEST_PAYMENTS:
    demo_pay = Provider.search([("code", "=", "demo"), ("company_id", "=", company.id)], limit=1)
    if demo_pay:
        demo_pay.write({"is_published": True, "sequence": 99})
        log("TEST ONLY: Demo payment provider published (fake card payments)")

# 4. Checkout settings ------------------------------------------------------------
website.write({
    "account_on_checkout": "optional",         # guest checkout, account offered after
    "send_abandoned_cart_followup": True,
    "cart_abandoned_delay": 1.0,               # hours
})
View = env["ir.ui.view"].with_context(website_id=website.id, active_test=False)
terms = View.search([("key", "=", "website_sale.accept_terms_and_conditions")] + website.website_domain()).filter_duplicate()
terms.filtered(lambda v: not v.active).write({"active": True})
log("checkout: guest checkout, terms checkbox, abandoned-cart email after 1 hour")

env.cr.commit()
log("done")
