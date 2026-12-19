"""Afkary website redesign, Phase 5 (Arabic completeness and QA fixes).

Run inside an Odoo shell (after Phases 1-4 and installing afkary_website_arabic):
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase5.py

Fixes found by the Arabic/mobile audit:
  1. Governorates show in both languages ("Hawalli · حولي"): Odoo can't
     translate state names, and Arabic shoppers otherwise see English ones.
  2. Payment buttons: "Pay now" / "Place order" with Arabic labels
     (company settings; English "Confirm" showed on Arabic checkout).
  3. Cash on delivery marked live (it has no gateway; "test" showed a warning).
  4. Customer emails in Arabic: order confirmation and abandoned-cart
     subjects; payment received, order shipped and portal invitation in full.
  5. Contact page: Odoo's demo content (San Francisco map, "50,000+
     companies", generic FAQ) replaced; Odoo's contact form kept, in EN/AR.
  6. Homepage SEO title/description in Arabic.
Phrases inside Odoo's own templates that Odoo 20 leaves untranslated are in
the module custom_addons/afkary_website_arabic (i18n/ar.po), not here.
"""
from lxml import etree

WEBSITE_ID = 1
REWRITE_CONTACT_PAGE = True
WHATSAPP = None           # e.g. "+965 5000 0000"; same as Phase 4
EMAIL = None              # e.g. "hello@afkary.com"; contact-form messages go to the company email

AR = "ar_001"
MODULE = "__afkary__"
website = env["website"].browse(WEBSITE_ID)
company = website.company_id
View = env["ir.ui.view"].with_context(website_id=website.id, active_test=False)
whatsapp = WHATSAPP or "[+965 XXXX XXXX]"
email = EMAIL or "[hello@afkary.com]"


def log(msg):
    print(f"[phase5] {msg}")


def terms_of(field, value):
    terms = []
    field.translate(lambda term: terms.append(term) or term, value)
    return terms


def translate(record, field, en_value, ar_value):
    en_terms, ar_terms = terms_of(record._fields[field], en_value), terms_of(record._fields[field], ar_value)
    if len(en_terms) != len(ar_terms):
        log(f"WARNING {record._name}({record.id}).{field}: {len(en_terms)} EN vs {len(ar_terms)} AR phrases")
    mapping = {en: ar for en, ar in zip(en_terms, ar_terms) if en != ar}
    if mapping:
        record.update_field_translations(field, {AR: mapping})


def website_view(key):
    return View.search([("key", "=", key)] + website.website_domain()).filter_duplicate()


def write_arch(key, en_arch, ar_arch):
    website_view(key).write({"arch_db": en_arch})
    view = website_view(key)
    if view.website_id and view.arch_fs:
        view.arch_fs = False        # see Phase 4: dev_mode "xml" would render the file instead
    translate(view, "arch_db", en_arch, ar_arch)
    return view


def esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# 1. Governorates in both languages ---------------------------------------------------
GOVERNORATES = {
    "KW-KU": "Capital (Al Asimah) · العاصمة",
    "KW-HA": "Hawalli · حولي",
    "KW-FA": "Farwaniya · الفروانية",
    "KW-MU": "Mubarak Al-Kabeer · مبارك الكبير",
    "KW-AH": "Ahmadi · الأحمدي",
    "KW-JA": "Jahra · الجهراء",
}
kw = env.ref("base.kw")
for state in env["res.country.state"].search([("country_id", "=", kw.id)]):
    if state.code in GOVERNORATES and state.name != GOVERNORATES[state.code]:
        state.name = GOVERNORATES[state.code]
log("governorates: bilingual names")

# 2. Payment button labels -------------------------------------------------------------
company.write({"pay_now_label": "Pay now", "pay_later_label": "Place order"})
company.with_context(lang=AR).write({"pay_now_label": "ادفع الآن", "pay_later_label": "تأكيد الطلب"})

# 3. Cash on delivery: no gateway, so no test mode -----------------------------------
cod = env["payment.provider"].search([("custom_mode", "=", "cash_on_delivery"), ("company_id", "=", company.id)])
cod.write({"is_live": True})
log("payment labels set; cash on delivery live")

# 4. Customer emails in Arabic -----------------------------------------------------------
EMAILS = {
    "sale.mail_template_sale_confirmation": {
        "subject": "{{ object.company_id.name }} - طلب رقم {{ object.name or 'n/a' }} {{ object.client_order_ref and ('(' + object.client_order_ref + ')') or '' }}",
    },
    "website_sale.mail_template_sale_cart_recovery": {
        "subject": "سلّتك بانتظارك",
    },
    "sale.mail_template_sale_payment_executed": {
        "subject": "{{ object.company_id.name }} - {{ (object.get_portal_last_transaction().state == 'pending') and 'طلب بانتظار الدفع' or 'طلب' }} (المرجع {{ object.name or 'n/a' }})",
        "body_html": """<div style="margin: 0px; padding: 0px;" dir="rtl">
    <p style="margin: 0px; padding: 0px; font-size: 12px;">
        <t t-set="transaction_sudo" t-value="object.get_portal_last_transaction()"></t>
        مرحباً،
        <br><br>
        الدفعة ذات المرجع
        <span style="font-weight:bold;" t-out="transaction_sudo.reference or ''">SOOO49</span>
        بمبلغ
        <span style="font-weight:bold;" t-out="format_amount(transaction_sudo.amount, object.currency_id) or ''">10.000 KD</span>
        لطلبك
        <span style="font-weight:bold;" t-out="object.name or ''">S00049</span>
        <t t-if="transaction_sudo and transaction_sudo.state == 'pending'">
            قيد المعالجة.
            <br>
            <t t-if="object.currency_id.compare_amounts(object.amount_paid + transaction_sudo.amount, object.amount_total) &gt;= 0 and object.state in ('draft', 'sent')">
                سيتم تأكيد طلبك فور تأكيد الدفع.
            </t>
            <t t-else="">
                بعد التأكيد، سيتبقى مبلغ
                <span style="font-weight:bold;" t-out="format_amount(object.amount_total - object.amount_paid - transaction_sudo.amount, object.currency_id) or ''">10.000 KD</span>
                للدفع.
            </t>
        </t>
        <t t-else="">
            تم تأكيدها.
            <t t-if="object.currency_id.compare_amounts(object.amount_paid, object.amount_total) &lt; 0">
                <br>
                المبلغ المتبقي للدفع:
                <span style="font-weight:bold;" t-out="format_amount(object.amount_total - object.amount_paid, object.currency_id) or ''">10.000 KD</span>
            </t>
        </t>
        <br><br>
        شكراً لثقتك بنا!
        <br>
        لا تتردد في التواصل معنا إذا كان لديك أي استفسار.
        <t t-if="not is_html_empty(object.user_id.signature)">
            <div data-o-mail-quote="1">--<br data-o-mail-quote="1"><t t-out="object.user_id.signature or ''">Mitchell Admin</t></div>
        </t>
    </p>
</div>""",
    },
    "stock.mail_template_data_delivery_confirmation": {
        "subject": "{{ object.company_id.name }} - أمر التوصيل (المرجع {{ object.name or 'n/a' }})",
        "body_html": """<div style="margin: 0px; padding: 0px;" dir="rtl">
    <p style="margin: 0px; padding: 0px; font-size: 13px;">
        مرحباً <t t-out="object.partner_id.name or ''">Brandon Freeman</t>،<br><br>
        <t t-if="hasattr(object, 'delivery_type') and object.delivery_type == 'in_store'">
            تم استلام طلبك.
        </t>
        <t t-else="">
            يسعدنا إبلاغك بأن طلبك في الطريق إليك.
        </t>
        <t t-if="hasattr(object, 'carrier_tracking_ref') and object.carrier_tracking_ref">
            رقم التتبع:
            <strong>
            <t t-if="object.carrier_tracking_url">
                <t t-set="multiple_carrier_tracking" t-value="object.get_multiple_carrier_tracking()"></t>
                <t t-if="multiple_carrier_tracking">
                    <t t-foreach="multiple_carrier_tracking" t-as="line">
                        <br><a t-att-href="line[1]" target="_blank" t-out="line[0] or ''"></a>
                    </t>
                </t>
                <t t-else="">
                    <a t-attf-href="{{ object.carrier_tracking_url }}" target="_blank" t-out="object.carrier_tracking_ref or ''"></a>.
                </t>
            </t>
            <t t-else="">
                <t t-out="object.carrier_tracking_ref or ''"></t>.
            </t>
            </strong>
        </t>
        <br><br>
        تجد تفاصيل أمر التوصيل في المرفق.<br><br>
        مع الشكر،
        <t t-if="user.signature">
            <br>
            <div data-o-mail-quote="1">--<br data-o-mail-quote="1"><t t-out="user.signature or ''">Mitchell Admin</t></div>
        </t>
    </p>
</div>""",
    },
    "auth_signup.portal_set_password_email": {
        "subject": "حسابك لدى {{ object.company_id.name }}",
        "body_html": """<t>
                <div dir="rtl">
                عزيزي/عزيزتي <t t-out="object.name or ''">Marc Demo</t>،<br> <br>
                مرحباً بك في بوابة عملاء <t t-out="object.company_id.name">YourCompany</t>!<br><br>
                تم إنشاء حساب لك باسم المستخدم: <t t-out="object.login">demo</t><br><br>
                اضغط على الزر أدناه لاختيار كلمة المرور وتفعيل حسابك.
                <div style="margin: 16px 0px 16px 0px; text-align: center;">
                    <a t-att-href="object.partner_id._get_signup_url()" t-attf-style="display: inline-block; padding: 10px; text-decoration: none; font-size: 12px; background-color: {{object.company_id.email_secondary_color or '#875A7B'}}; color: {{object.company_id.email_primary_color or '#FFFFFF'}}; border-radius: 5px;">
                        <strong>تفعيل الحساب</strong>
                    </a>
                </div>
                <t t-out="ctx.get('welcome_message') or ''">Welcome to our company's portal.</t>
                </div>
            </t>""",
    },
}
for xmlid, vals in EMAILS.items():
    tmpl = env.ref(xmlid, raise_if_not_found=False)
    if tmpl:
        tmpl.with_context(lang=AR).write(vals)
log(f"emails: Arabic for {len(EMAILS)} customer templates")

# 5. Contact page --------------------------------------------------------------------------
about_img = env.ref(f"{MODULE}.img_about", raise_if_not_found=False)


def contact(T):
    generic = env.ref("website.contactus")
    tree = etree.fromstring(generic.with_context(lang="en_US").arch_db)
    wrap = tree.xpath("//div[@id='wrap']")[0]
    aside = wrap.xpath("./section[contains(@class,'s_form_aside')]")[0]
    for el in list(wrap):
        if el is not aside:
            wrap.remove(el)
    # Plain section: no decorative shape.
    aside.attrib.pop("data-oe-shape-data", None)
    for shape in aside.xpath("./div[contains(@class,'o_we_shape')]"):
        aside.remove(shape)
    aside.set("class", "s_form_aside o_cc o_cc1 pt64 pb64")
    aside.xpath(".//h1")[0].text = T("Contact us", "اتصل بنا")
    aside.xpath(".//p[contains(@class,'lead')]")[0].text = T(
        "Questions about an order, a product or a gift? Send us a message, or WhatsApp us for a faster reply.",
        "لديك سؤال عن طلب أو منتج أو هدية؟ أرسل لنا رسالة، أو راسلنا عبر واتساب لرد أسرع.")
    # B2C shop: no "Company" field.
    company_field = aside.xpath(".//input[@name='company']/ancestor::div[contains(@class,'s_website_form_field')][1]")
    if company_field:
        company_field[0].getparent().remove(company_field[0])
    labels = {"name": ("Name", "الاسم"), "phone": ("Phone number", "رقم الهاتف"),
              "email_from": ("Email", "البريد الإلكتروني"), "subject": ("Subject", "الموضوع"),
              "description": ("Message", "رسالتك")}
    placeholders = {"name": ("Your name", "اسمك"), "phone": ("+965 5000 0000", "+965 5000 0000"),
                    "email_from": ("you@example.com", "you@example.com"),
                    "subject": ("Order number or question", "رقم الطلب أو موضوع السؤال"),
                    "description": ("How can we help?", "كيف يمكننا مساعدتك؟")}
    for name, (en, ar) in labels.items():
        field = aside.xpath(f".//*[@name='{name}']/ancestor::div[contains(@class,'s_website_form_field')][1]")[0]
        field.xpath(".//span[contains(@class,'s_website_form_label_content')]")[0].text = T(en, ar)
        field.xpath(f".//*[@name='{name}']")[0].set("placeholder", T(*placeholders[name]))
    for desc in aside.xpath(".//span[contains(@class,'s_website_form_field_description')]"):
        desc.text = T("We usually reply within one working day.", "نرد عادةً خلال يوم عمل واحد.")
    aside.xpath(".//a[contains(@class,'s_website_form_send')]")[0].text = T("Send message", "إرسال الرسالة")
    img = aside.xpath(".//img")[0]
    if about_img:
        img.set("src", f"/web/image/{about_img.id}-{about_img.checksum[:8]}/afkary-placeholder-about.jpg")
    img.set("alt", T("Afkary store", "معرض أفكاري"))
    details = etree.fromstring(f"""<section class="s_three_columns o_cc o_cc2 pt48 pb48" data-snippet="s_three_columns" data-name="Other ways to reach us">
        <div class="container">
            <div class="row">
                <div class="col-lg-4 pt16 pb16">
                    <h2 class="h5">{esc(T("WhatsApp", "واتساب"))}</h2>
                    <p class="mb-0"><span class="o_force_ltr">{esc(whatsapp)}</span><br/>{esc(T("[Saturday to Thursday, 9am–10pm]", "[السبت إلى الخميس، 9 ص–10 م]"))}</p>
                </div>
                <div class="col-lg-4 pt16 pb16">
                    <h2 class="h5">{esc(T("Email", "البريد الإلكتروني"))}</h2>
                    <p class="mb-0">{esc(email)}</p>
                </div>
                <div class="col-lg-4 pt16 pb16">
                    <h2 class="h5">{esc(T("Visit us", "زورونا"))}</h2>
                    <p class="mb-0"><a href="/stores">{esc(T("Store locations and opening hours", "مواقع المعارض وأوقات العمل"))}</a></p>
                </div>
            </div>
        </div>
    </section>""")
    wrap.append(details)
    return etree.tostring(tree, encoding="unicode")


if REWRITE_CONTACT_PAGE:
    en_arch, ar_arch = contact(lambda en, ar: en), contact(lambda en, ar: ar)
    write_arch("website.contactus", en_arch, ar_arch)
    page = env["website.page"].search([("url", "=", "/contactus"), ("website_id", "=", website.id)], limit=1) \
        or env["website.page"].search([("url", "=", "/contactus")], limit=1)
    page.write({"website_meta_title": "Contact us | Afkary",
                "website_meta_description": "Contact Afkary by message, WhatsApp or in store."})
    page.with_context(lang=AR).write({"website_meta_title": "اتصل بنا | أفكاري",
                                      "website_meta_description": "تواصل مع أفكاري برسالة أو عبر واتساب أو في المعرض."})
    log("contact page rewritten (Odoo's contact form kept)")

# 6. Homepage SEO in Arabic ---------------------------------------------------------------
home = env["website.page"].search([("view_id", "=", website_view("website.homepage").id)], limit=1)
home.write({"website_meta_title": "Afkary | Home décor, kitchenware & gifts in Kuwait",
            "website_meta_description": "Home accessories, kitchenware and gifts for modern living in Kuwait. Delivery to all six governorates, cash on delivery or KNET."})
home.with_context(lang=AR).write({
    "website_meta_title": "أفكاري | ديكور المنزل وأدوات المطبخ والهدايا في الكويت",
    "website_meta_description": "إكسسوارات منزلية وأدوات مطبخ وهدايا لأسلوب حياة عصري في الكويت. التوصيل لجميع المحافظات، والدفع عند الاستلام أو كي نت."})
log("homepage SEO title/description in English and Arabic")

env.registry._signal_changes(env.cr, ["default", "templates", "routing"])
env.cr.commit()
log("done")
