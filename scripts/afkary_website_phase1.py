"""Afkary website redesign, Phase 1 (foundations).

Run inside an Odoo shell:
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase1.py

What it does (see docs/afkary-website-redesign.md, section 20, Phase 1):
  1. Website runs on the Kuwaiti company in KWD (3 decimals), with one KWD
     pricelist and no currency switcher.
  2. Website identity: name, languages (English + Arabic).
  3. Theme: colours, fonts, buttons, inputs, header and footer templates,
     written through the same API the website editor uses, so staff can keep
     changing everything from Website > Edit > Theme.
  4. CLEAN_DEMO=True only: unpublishes Odoo demo products and deletes demo
     eCommerce categories. Leave it False on a real database.

Everything is idempotent: running it twice gives the same result.
"""

WEBSITE_ID = 1
WEBSITE_NAME = "Afkary"
COMPANY_NAME = "Afkary"          # renames the KWD company; None keeps its name
CURRENCY_SYMBOL = "KD"           # res.currency.symbol is not translatable
CLEAN_DEMO = False               # scratch/demo database only

COLORS = {                       # user_color_palette.scss
    "o-color-1": "#262626",      # primary: charcoal (buttons)
    "o-color-2": "#5B6150",      # secondary: deep olive
    "o-color-3": "#E7DED2",      # light: soft beige (panels)
    "o-color-4": "#FAF8F5",      # body background: warm ivory
    "o-color-5": "#262626",      # dark: charcoal (text, footer)
    "menu": 1,                   # header on combination 1 (ivory)
    "footer": 5,                 # footer on combination 5 (charcoal)
    "copyright": 5,
    # Dark combinations (4 and 5, charcoal background): readable links and
    # ivory primary buttons, otherwise charcoal buttons vanish on charcoal.
    "o-cc4-headings": "o-color-4",
    "o-cc4-text": "o-color-3",
    "o-cc4-link": "#CFC6BA",
    "o-cc4-btn-primary": "o-color-4",
    "o-cc5-headings": "o-color-4",
    "o-cc5-text": "o-color-3",
    "o-cc5-link": "#CFC6BA",
    "o-cc5-btn-primary": "o-color-4",
}

VALUES = {                       # user_values.scss
    "font": "'Inter'",
    "headings-font": "'Playfair Display'",
    "navbar-font": "'Inter'",
    "buttons-font": "'Inter'",
    # Prices on the product page sit in an .h5 wrapper: keep small headings in
    # Inter so prices never use Playfair's old-style numerals.
    "h5-font": "'Inter'",
    "h6-font": "'Inter'",
    "headings-font-weight": "500",
    "btn-font-weight": "600",
    "btn-border-radius": "0.25rem",
    "btn-border-radius-sm": "0.25rem",
    "btn-border-radius-lg": "0.25rem",
    "btn-padding-y": ".75rem",
    "btn-padding-x": "1.75rem",
    "btn-padding-y-lg": ".9rem",
    "btn-padding-x-lg": "2rem",
    "input-border-radius": "0.25rem",
    "input-border-radius-sm": "0.25rem",
    "input-border-radius-lg": "0.25rem",
    "btn-ripple": "false",
    "header-template": "'sales_two'",   # Phase 4 header
    "footer-template": "'links'",
}
# Self-hosted Google fonts (downloaded once by Odoo, then served locally).
LOCAL_FONTS = ["Inter", "Playfair Display"]

HEADER_TEMPLATE = "website.template_header_sales_two"
FOOTER_TEMPLATE = "website.template_footer_links"

# ---------------------------------------------------------------------------
website = env["website"].browse(WEBSITE_ID)
View = env["ir.ui.view"].with_context(website_id=website.id, active_test=False)


def log(msg):
    print(f"[phase1] {msg}")


def toggle_views(enable=(), disable=()):
    """Same semantics as /website/theme_customize_data (copy-on-write per website)."""
    def find(keys):
        return View.search([("key", "in", list(keys))] + website.website_domain()).filter_duplicate()
    if disable:
        find(disable).filtered("active").write({"active": False})
    if enable:
        find(enable).filtered(lambda v: not v.active).write({"active": True})


# 1. Company, currency, warehouse, pricelist ----------------------------------
kwd = env.ref("base.KWD")
kwd.write({"active": True, "symbol": CURRENCY_SYMBOL, "position": "after"})
company = env["res.company"].search([("currency_id", "=", kwd.id)], limit=1)
assert company, "No company in KWD: create Afkary's company first"
if COMPANY_NAME and company.name != COMPANY_NAME:
    company.name = COMPANY_NAME
log(f"company: {company.name} ({company.currency_id.name}, rounding {kwd.rounding})")

Warehouse = env["stock.warehouse"].sudo()
warehouse = Warehouse.search([("company_id", "=", company.id)], limit=1)
if not warehouse:
    warehouse = Warehouse.with_company(company).create(
        {"name": f"{company.name} Main", "code": "AFK", "company_id": company.id}
    )
    log(f"created warehouse {warehouse.name}")

website.write({
    "name": WEBSITE_NAME,
    "company_id": company.id,
    "warehouse_id": warehouse.id,
    "language_ids": [(6, 0, (env["res.lang"]._lang_get("en_US") | env["res.lang"]._lang_get("ar_001")).ids)],
    "default_lang_id": env["res.lang"]._lang_get("en_US").id,
})

Pricelist = env["product.pricelist"].with_context(active_test=False)
kwd_pricelist = Pricelist.search([("currency_id", "=", kwd.id), ("company_id", "in", [False, company.id])], limit=1)
if not kwd_pricelist:
    kwd_pricelist = Pricelist.create({
        "name": "Kuwait (KWD)",
        "currency_id": kwd.id,
        "company_id": company.id,
    })
kwd_pricelist.write({"active": True, "website_id": website.id, "selectable": True, "sequence": 1})
# Other pricelists this website could use (shared or same company, other currency) are archived.
others = Pricelist.search([
    ("id", "!=", kwd_pricelist.id), ("active", "=", True),
    ("company_id", "in", [False, company.id]),
    ("website_id", "in", [False, website.id]),
])
if others:
    log(f"archiving pricelists: {others.mapped('name')}")
    others.write({"active": False})

# No currency/pricelist switcher in header or footer.
toggle_views(disable=[
    "website_sale.header_pricelist_selector",
    "website_sale.footer_pricelist_selector",
    "website_sale.footer_pricelist_selector_with_language_selector",
])

# 2. Header elements -----------------------------------------------------------
HEADER_TEMPLATES = [f"website.template_header_{n}" for n in (
    "default", "hamburger", "boxed", "stretch", "vertical", "search",
    "sales_one", "sales_two", "sales_three", "sales_four", "sidebar")]
toggle_views(
    enable=[HEADER_TEMPLATE, "website.header_search_box", "website.header_language_selector"],
    disable=[t for t in HEADER_TEMPLATES if t != HEADER_TEMPLATE] + [
        "website.header_call_to_action",       # "Contact us" button
        # header_text_element: kept, it holds the announcement line (Phase 4)
        "website.no_autohide_menu",
    ],
)
FOOTER_TEMPLATES = [f"website.template_footer_{n}" for n in (
    "descriptive", "centered", "links", "minimalist", "contact", "call_to_action",
    "headline", "mega", "mega_cards", "mega_columns", "mega_links", "slideout")]
toggle_views(enable=[FOOTER_TEMPLATE], disable=[t for t in FOOTER_TEMPLATES if t != FOOTER_TEMPLATE])

# 3. Theme variables (same calls as Website > Edit > Theme) --------------------
Assets = env["website.assets"].with_context(website_id=website.id)
Assets.make_scss_customization("/website/static/src/scss/options/colors/user_color_palette.scss", dict(COLORS))
values = dict(VALUES)
values["google-local-fonts"] = "(" + ", ".join(f"'{f}': ''" for f in LOCAL_FONTS) + ")"
# Fonts already downloaded keep their attachment id (no second download).
current = env["ir.attachment"].search([("name", "in", [f"{f} (google-font)" for f in LOCAL_FONTS])])
for att in current:
    font = att.name.removesuffix(" (google-font)")
    values["google-local-fonts"] = values["google-local-fonts"].replace(f"'{font}': ''", f"'{font}': {att.id}")
Assets.make_scss_customization("/website/static/src/scss/options/user_values.scss", values)
log("theme colours, fonts, buttons, header and footer written")

# 4. Demo clean-up (scratch only) ----------------------------------------------
if CLEAN_DEMO:
    # Unpublish rather than archive: some demo records are also system products
    # (delivery, deposit, expenses) that other apps still need.
    demo_ids = env["ir.model.data"].search([("model", "=", "product.template")]).mapped("res_id")
    demo = env["product.template"].browse(demo_ids).exists().filtered("is_published")
    demo.write({"is_published": False})
    log(f"unpublished {len(demo)} demo products from the website")
    cats = env["product.public.category"].search([])
    cats.unlink()
    log(f"deleted {len(cats)} demo eCommerce categories")

env.cr.commit()
log("done")
