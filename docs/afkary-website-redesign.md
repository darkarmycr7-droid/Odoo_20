# Afkary website redesign for Odoo 20: strategy and implementation guide

Prepared 13 Dec 2026. Prototype canvas: https://claude.ai/artifact/2j9oo1GrRKxcik2pcVPxve
(desktop homepage, English mobile homepage, Arabic right-to-left mobile homepage, shop page, product page).

Legend used throughout:
- **N, native**: available in Odoo 20 Community today, and checked in this install's source (`website`, `website_sale`, `website_sale_stock`, `payment_aps`, `delivery`, `base_address_extended`).
- **C, configuration**: native, but needs back-office setup or data entry.
- **M, extra Odoo module**: an official Odoo module that ships with the source but is not installed yet (free, install from Apps).
- **X, custom or third-party**: needs custom development or a module from outside Odoo.

Facts I don't know are shown in [brackets], for example the free-delivery threshold, WhatsApp number, branch names and exchange window. Fill them in before launch.

---

## 0. Review of the current website (localhost:8069)

What the site serves today:

| Area | Current state | Problem | What the redesign does |
|---|---|---|---|
| Brand | Title "My Website", company "My Company (San Francisco)", Odoo logo | Afkary isn't recognisable anywhere | Afkary logo, favicon, site name and meta titles in EN and AR |
| Homepage | Almost empty: two search bars, the default text blocks and social icons. No hero, products or categories | Nothing to shop from the first screen | 12-section commerce homepage (section 5) |
| Currency | Prices in **USD** with a USD/EUR switcher; the website company is San Francisco (USD). A "KW Company" with KWD exists but isn't the website's company | Kuwaiti customers see dollars | The website uses the KWD company, or a KWD pricelist; remove the currency switcher |
| Catalogue | Odoo demo products (desks, chairs, "Warranty", "Office Design Software") with demo attributes (Legs, Duration) | Demo data on a live shop destroys trust | Archive the demo products and attributes; import Afkary's real catalogue |
| Header | Default header, phone +1 555… shown twice, language and currency pickers spread out | Crowded with no hierarchy, wrong contact details | "Sales"-style header: logo, big search, AR switch, account, wishlist, cart. Mega menu below |
| Footer | Demo text ("disruptive products…"), example email, San Francisco copyright, "Powered by Odoo" | Unprofessional; no policies, payment marks or WhatsApp | 4-column footer with policies, contact, stores, social links and payment marks |
| Arabic | `ar_001` is active and RTL works natively, but nothing is translated | The Arabic site is half English | Full translation pass with an Arabic font and Arabic SEO fields |
| Pages | `/aboutus` returns 404; `/contactus` is the default | Footer links lead to dead or empty pages | Create About, Delivery, Returns & exchanges, Privacy, Terms, FAQ and Stores pages |
| Payments | Only the `payment_demo` and `payment_custom` providers are installed | Can't take real payments | Amazon Payment Services (KNET, Visa, Mastercard), plus cash on delivery if you offer it |

---

## 1. Three design concepts

### Concept A: "Warm Minimal" (recommended)
Ivory ground, charcoal type, an olive accent and beige panels. Playfair Display headings over Inter body text, generous white space, square-cornered photography with a 6 px radius. Calm and homely, like a well-kept home rather than a catalogue. It fits home décor, kitchen and gifting, and it lets product photos carry the colour.

### Concept B: "Nordic Light"
Pure white ground, black type, natural oak (#C8A27A) as the only accent. Inter for everything (no serif), with a dense 5-column grid and very small type. Clean and efficient, IKEA/MUJI-adjacent. Risk: it reads as a generic template, and it is cold for Ramadan, Eid and gifting campaigns.

### Concept C: "Desert Modern"
Sand ground (#EFE6D8), terracotta accent (#B5553A), deep teal (#1F4E4F) and a display serif in large sizes. Full-bleed imagery and stronger colour blocks. Distinctive and regional. Risk: the strong accents compete with colourful products (toys, seasonal items), it needs top-quality photography everywhere, and it ages faster.

## 2. Comparison

| | A Warm Minimal | B Nordic Light | C Desert Modern |
|---|---|---|---|
| Premium feel | High | Medium | High |
| Fits the range (décor + kitchen + toys + seasonal) | High: neutral ground suits any product | Medium | Medium: colours clash with toys |
| Fits Ramadan, Eid and National Day campaigns | High: the olive or charcoal banner swaps per season | Low | High |
| Photo quality it demands | Medium | Low | High |
| Arabic rendering | Good (IBM Plex Sans Arabic pairs well) | Good | Good |
| Ease for non-technical staff in Odoo | High: 3 theme colours plus default blocks | High | Medium: many custom background colours |
| Risk of looking like a template | Low | High | Low |

## 3. Recommended direction

**Concept A, Warm Minimal**, built on your palette with three refinements:
1. **Taupe #B5A18B is decorative only.** It has 2.35:1 contrast on ivory, which fails for text. Use it for dividers and icon fills, never for text or buttons.
2. **Add Deep Olive #5B6150** for olive text and campaign panels (6.06:1 on ivory, passes AA). Keep #7C826B for large fills and icons only (3.76:1).
3. **Add Clay #9A4B32** as the single "Offer" colour (5.78:1). Offers stay quiet and premium, with no red stickers.

## 4. Colour palette

| Role | Name | HEX | Use | Contrast on ivory |
|---|---|---|---|---|
| Background | Warm Ivory | #FAF8F5 | Page background, cards on beige | — |
| Surface | Soft Beige | #E7DED2 | Hero panel, promo panels, hairlines | 1.15 (surface only) |
| Surface 2 | Oat | #EFEAE3 | Product image background, delivery box | — |
| Decorative | Taupe | #B5A18B | Dividers, separators in the dark bar | 2.35, **no text** |
| Primary | Charcoal | #262626 | Text, primary buttons, footer, announcement bar | 15.1 |
| Accent | Olive | #7C826B | Icons, large fills, swatches | 3.76 (large or icon only) |
| Accent dark | Deep Olive | #5B6150 | Eyebrow labels, campaign panels, links | 6.06 |
| Secondary text | Stone | #6B645C | Captions, old prices, meta text | 5.5 |
| Offer | Clay | #9A4B32 | "Offer" ribbon, Offers menu item | 5.78 |
| Border | Linen | #D9CFC2 | Input borders, outline pills | — |
| Footer text | Mist | #CFC6BA | Links on charcoal | 8.96 on charcoal |
| WhatsApp | WhatsApp green | #25D366 | WhatsApp button only | — |

**Odoo mapping** (Website › Edit › Theme › Colors, applied in Phase 1): Color 1 (primary) = #262626, Color 2 (secondary) = #5B6150, Color 3 (light) = #E7DED2, Color 4 (body background) = #FAF8F5, Color 5 (dark) = #262626. Header on colour combination 1, footer and copyright on combination 5; combinations 4 and 5 use #CFC6BA links and ivory primary buttons.

## 5. Typography

| | English | Arabic |
|---|---|---|
| Display and headings | **Playfair Display** 500 (600 for the logo) | **IBM Plex Sans Arabic** 600 (Arabic has no matching serif; a clean sans keeps it premium) |
| Body, UI, prices | **Inter** 400/500/600 | **IBM Plex Sans Arabic** 400/500 |
| Alternative Arabic display | — | Noto Naskh Arabic 600, for campaign headlines only if you want a more traditional feel |

Rules:
- **Never use letter-spacing or uppercase on Arabic**: letter-spacing breaks the joining of Arabic letters. The Arabic prototype drops both.
- Arabic needs about 1.3 line height (vs 1.1 for Playfair) and looks ~10% smaller at the same size, so bump Arabic headings one step.
- Prices: always 3 decimals, as in `4.750 KD` / `4.750 د.ك`. Use Western digits in both languages (the Kuwaiti retail norm, and Odoo's default for `ar_001`).

Type scale (desktop / mobile):

| Token | Desktop | Mobile | Font |
|---|---|---|---|
| H1 hero | 60 px / 1.08 | 38 px | Playfair 500 |
| H2 section | 38 px | 26 px | Playfair 500 |
| H3 card or panel | 24 px | 20 px | Playfair 500 |
| Eyebrow | 12 px, 600, +0.18em, uppercase (EN only) | 11 px | Inter |
| Body | 16 px / 1.6 | 15 px | Inter 400 |
| Product name | 15 px | 13 px | Inter 400 |
| Price | 15 px 600 (product page: 24 px) | 15 px 600 | Inter |
| Caption | 12–13 px | 12 px | Inter |

Odoo: Theme › Fonts lets you add Google Fonts by name. Set Headings = Playfair Display, Body = Inter, Buttons = Inter. Add IBM Plex Sans Arabic as described in section 13.

## 6. Components

- **Buttons**: primary is charcoal with ivory text, 4 px radius, 15 px vertical padding, 14 px Inter 600 with +0.04em spacing. Secondary is a 1 px charcoal outline. On dark panels, use an ivory button. Minimum height 44 px (52 px on the product page). No gradients, no shadows.
- **Radius**: 4 px for buttons and inputs, 6 px for images and cards, 8 px for banners, 999 px for pills and icon buttons.
- **Shadows**: none. Separate with an #E7DED2 hairline or a surface colour change.
- **Icons**: 1.5 px outline (stroke), 20–24 px, charcoal (olive for trust icons). Odoo 20 ships its own `oi` icon set in the editor; pick outline icons from it.
- **Product card**: 1:1 image on an #EFEAE3 background, ribbon top-left (New = charcoal, Best seller = deep olive, Offer = clay), wishlist heart top-right in a 40 px ivory circle, then category (12 px stone), name (15 px), price (15 px 600) and the old price struck through in stone. On desktop listing pages, no add-to-cart button on the card (it's cleaner, and the click goes to the product page). The add-to-cart button is shown only in the Best sellers block.
- **Section spacing**: 88 px between homepage sections on desktop, 44 px on mobile. Container max 1360 px with 40 px side padding (16 px on mobile). Grid gap 24 px (12 px on mobile).

## 7. Homepage wireframe (top to bottom)

```
┌───────────────────────────────────────────────────────────────┐
│ ANNOUNCEMENT  Free delivery over [X] KD · Same-day · WhatsApp │ charcoal, 38px
├───────────────────────────────────────────────────────────────┤
│ AFKARY  [ Search home décor, kitchenware, gifts…  ]  العربية 👤 ♡ 🛍 │ 80px
│ New In  Home Décor  Kitchen  Household  Gifts  Kids  Rooms  Ramadan  Offers │ mega menu
├───────────────────────────────┬───────────────────────────────┤
│ WINTER COLLECTION 2026        │                               │
│ Warmth, made at home.         │       HERO PHOTO 16:10        │ beige
│ [Shop the collection] [New]   │                               │
├───────────────────────────────┴───────────────────────────────┤
│ 🚚 Delivery Kuwait │ 💳 KNET/Visa/MC │ 💬 WhatsApp │ ⇄ Exchanges │ trust strip
├───────────────────────────────────────────────────────────────┤
│ Shop by category                                   View all → │
│ [4:5][4:5][4:5][4:5][4:5][4:5]   6 categories                 │
├───────────────────────────────────────────────────────────────┤
│ New arrivals (dynamic, 4 columns, 1:1)                        │
├───────────────────────────────────────────────────────────────┤
│ [ CAMPAIGN PHOTO 3:2 ]│ Ramadan at home  [Explore] deep olive │ seasonal
│ [Girgian 16:9]   [Eid 16:9]   [National Day 16:9]             │
├───────────────────────────────────────────────────────────────┤
│ Best sellers · Trending · Under 5 KD        ‹ ›  (carousel)   │
├───────────────────────────────────────────────────────────────┤
│ Shop by room: [ Living 2×2 ][Kitchen][Bedroom]                │
│                             [Bath   ][Outdoor]                │
├───────────────────────────────────────────────────────────────┤
│ The gift edit, all under 10 KD [Shop gifts] │ [ GIFT PHOTO ]  │ beige
├───────────────────────────────────────────────────────────────┤
│ Be first to new collections   [email______] [Subscribe]       │
├───────────────────────────────────────────────────────────────┤
│ FOOTER: brand+WhatsApp │ Shop │ Customer service │ Visit us   │ charcoal
│ © Afkary · Privacy · Terms           KNET VISA MC Apple Pay   │
└───────────────────────────────────────────────────────────────┘
                                          (WhatsApp floating button)
```

### Section-by-section specification

| # | Section | Purpose | Layout | Background | Typography | Images | Suggested content | Odoo block | Desktop | Mobile | Difficulty |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Announcement bar | Delivery promise, reduce hesitation | One centred line, 3 messages | Charcoal #262626 | Inter 13 px ivory | — | "Free delivery over [X] KD · Same-day in [areas] · WhatsApp +965 …" | **Announcement Scroll** block (or a slim Text block with a charcoal background) dropped at the very top of the header area, which Odoo shares across all pages | 3 messages on one line | One message, or the scrolling version | Easy |
| 2 | Header | Brand, search first, account and cart | Logo left, search fills the middle, icons right | Ivory, hairline below | Logo: Playfair 30 px +0.14em | Logo SVG/PNG, 360×80 | — | Header template **Sales** (sales one to four) or **Search**; set Theme › Header | One row, 80 px | Hamburger, AR, logo, wishlist, cart; full-width search below | Easy |
| 3 | Main navigation | Category entry points | Text links with mega menu panels | Ivory | Inter 14 px 500 | Mega menu thumbnails, 600×600 | New In · Home Décor · Kitchen & Dining · Household · Gifts · Kids & Toys · Shop by Room · Ramadan & Eid · Offers | Menu editor › "Mega menu"; templates **Thumbnails**, **Multi-menus**, **Images subtitles** | Full-width mega panel: 3–4 link columns plus 1 image | Off-canvas menu (hamburger header) with chips below the header | Medium |
| 4 | Hero | Campaign storytelling plus one CTA | 5/12 text and 7/12 photo split | Beige #E7DED2 | Eyebrow, H1 60 px, body 17 px | Desktop 1600×1000 (16:10); mobile 1080×1350 (4:5) | "Winter Collection 2026 / Warmth, made at home." CTA "Shop the collection" | **Image - Text** or **Banner**; use "Visibility › Hide on mobile/desktop" for two versions with different crops | Split | Photo on top (4:5), text below, full-width button | Easy |
| 5 | Trust strip | Answer "can I trust them, will it arrive?" | 4 icon and text items | Ivory with bottom hairline | 14 px 600 + 14 px stone | Icons only | Delivery across Kuwait / KNET & cards / WhatsApp support / Easy exchanges | **Key benefits** or **Features** (icon columns) | 4 columns | 2×2 grid, 12 px | Easy |
| 6 | Shop by category | Fast routing | 6 equal cards, 4:5 | Ivory | H2 38 px; label 15 px 500 | 800×1000 (4:5), same background tone for all | 6 top-level categories | **Categories Showcase** / **Banner Categories**, or the **Category list** dynamic block (uses category images) | 6 columns | 3 columns × 2 rows | Easy |
| 7 | New arrivals | Show freshness, give a reason to return | 4-column product grid | Ivory | Eyebrow + H2 | Product 1:1, 1200×1200 | Latest 8 products | **Products** dynamic block (grid) › filter "Newest products" | 4 columns, 1–2 rows | 2 columns, 4 products | Easy |
| 8 | Seasonal collection | Campaign revenue (Ramadan, Eid, Girgian, National Day, Winter, Summer, Back to school) | Large split banner plus 3 smaller tiles | Deep olive #5B6150 panel (swap per season) | Ivory text; H2 44 px | Banner 1200×800 (3:2); tiles 960×540 (16:9) | See the campaign calendar in section 11 | **Collection Banner** / **Image - Text** with a coloured background; tiles = **Cards** or **Image gallery** | Split plus 3 tiles | Stacked: photo 4:3, text, button | Easy |
| 9 | Best sellers / trending | Social proof, add to cart from the homepage | Tab-style links plus a 4-across carousel with add-to-cart | Ivory | H2 + 15 px links | Product 1:1 | Best sellers / Trending / Under 5 KD | **Products** dynamic block (carousel) › filter "Best selling" (or a product tag), template with "Add to cart" | 4 visible, arrows | Horizontal swipe, ~2.3 visible | Easy |
| 10 | Shop by room | Inspiration, cross-category baskets | Bento: 1 large (2×2) plus 4 small | Ivory | Label chip, 14–15 px 600 | Large 1200×1200; small 800×600 | Living room, Kitchen, Bedroom, Bathroom, Outdoor & diwaniya | **Images Mosaic**, **Bento grid** or **Image gallery**; each image links to a product tag page (`/shop?tags=…`) | Bento | Living room full width, then a 2×2 grid | Medium |
| 11 | Promotional banner | Offers without a discount-store look | Text plus photo split | Beige | Clay eyebrow; H2 40 px | 1200×800 (3:2) | "The gift edit: thoughtful gifts, all under 10 KD" | **Image - Text** / **Banner** | Split | Text card only, photo optional | Easy |
| 12 | Newsletter | Retention | Centred, email plus button | Ivory | H2 34 px | — | "Be first to new collections" | **Newsletter** block (needs **M** `website_mass_mailing`) | Centred, 520 px | Stacked inputs | Easy |
| 13 | Footer | Service, trust, legal | 4 columns plus a bottom bar with payment marks | Charcoal | Mist #CFC6BA links | Payment logos (SVG) | Shop / Customer service / Visit us / social links | Footer template **Links** or **Mega links**; edit inline | 4 columns | Accordions (or stacked links) | Easy |
| 14 | WhatsApp | Instant help | Floating button | WhatsApp green | — | — | Agent name, opening message in AR and EN | **WhatsApp** block (native `s_whatsapp`, floating chat box) | Bottom right | Bottom right (bottom left in Arabic) | Easy |

## 8. Header and navigation

- **Header template**: **Sales 2** (Theme › Header; chosen in Phase 4). It has three rows: a charcoal announcement line with the language selector, then logo + search + cart + sign in, then the menu. The announcement line is the header's "Text" element: edit it in place (and in Arabic via Translate). Its colour is the Sales 2 "secondary colour" option. Turn on Language selector (as a text link "العربية" / "English", not flags), Sign in, Wishlist and Cart. Turn off the Currency selector, Call-to-action button and phone number.
- **Mega menu rather than dropdowns.** With 9 top-level groups and 4–8 subcategories each, a mega menu shows the whole range in one hover and gives room for one campaign image per menu. Native: Website › Edit › Menu › Edit menu › tick "Mega Menu" on an item, then choose a template (Thumbnails, Multi-menus, Images subtitles, Cards…).
  - Example, Home Décor: Vases & Vessels · Candles & Scents · Frames & Mirrors · Cushions & Throws · Baskets & Storage · Wall Décor | image card "Winter Collection →".
  - Kitchen & Dining: Serveware · Dinnerware · Glassware · Food Storage · Cookware · Tea & Coffee (dallah, finjan, tea sets) | image "Ramadan table →".
- **Sticky header**: Theme › Header › Scroll effect "Fixed" (or "Disappears" if you want more screen room on mobile).
- **Mobile**: the hamburger header template with the search bar shown below the logo row. The off-canvas menu lists the same categories; under the header, put a horizontally scrolling row of category chips made with the **Categories** dynamic block in "chips" style (verify the style in your editor) or plain buttons.

## 9. Product listing page (shop or category)

Settings in Website › Shop › Edit (shop page options, verified in Odoo 20):
- **Categories**: position "Top" (chips) on mobile; on desktop, "Sidebar" with the attribute filters. "Off-screen menu" is a good option on mobile.
- **Columns**: desktop **4**, tablet **3**, mobile **2** (the shop grid has 1–5 columns plus a separate mobile setting of 1 or 2 columns).
- **Image ratio**: **Default (1/1)** for the whole catalogue. Use Portrait (4/5) only if all your photos are portrait.
- **Design**: "Cards" or plain grid, no shadows. Products per page: 24 (desktop), with "Load more" or pagination.
- **Filters (N, C)**: Price range filter; "In stock" filter (`website_sale_stock`); "On sale" filter; attribute filters for Colour (swatch display type), Material, Size (set each attribute's eCommerce visibility to visible); Tags for Room and Occasion.
- **Sort**: Featured / Newest / Price low to high / Price high to low (native).
- **Breadcrumbs**: native on category and product pages.
- **Category header**: each eCommerce category has an editable description area. Write 2 lines of SEO intro text plus subcategory chips.
- **Ribbons (C, done in Phase 2)**: Website › eCommerce › Ribbons, badge style: "Offer" (clay, automatic when a comparison price is set), "New" (charcoal, automatic for 30 days), "Best seller" (deep olive, manual), "Sold out" (stone, automatic), with Arabic names. Order matters: Odoo shows the first ribbon that applies, so Offer sits above New.
- **Wishlist and compare (N)**: both are built into `website_sale` in Odoo 20. Enable them in the shop options and in Website settings.
- **Mobile filtering**: Odoo shows filters in an off-canvas panel on mobile with a "Filters" button. Keep at most 5 filter groups.

## 10. Product detail page

Product page options (verified): image size Small/Medium/**Big**, thumbnails **Left** (desktop), Zoom, **Buy Now**, **Ratings**, Compare, Tags, Wishlist, and **"Product Details" in accordion**.

Order, top to bottom on the right column:
1. Category eyebrow, product name (Playfair 36 px), rating stars (if Ratings is enabled)
2. Price in KWD, 24 px (struck-through compare price when on offer: "Comparison price" setting)
3. Short description (2 lines: the `description_ecommerce` field)
4. Variants: colour swatches, size as pills (attribute display type "Pills" / "Color")
5. Availability (`website_sale_stock`: "In stock / Only 3 left", configured per product)
6. Quantity, **Add to cart**, wishlist, then **Buy now** (outline)
7. Delivery and exchange box: a reusable text block saved as a custom snippet so it appears on every product page
8. Accordions: Dimensions & materials, Description, Care, Delivery & returns. Odoo 20's "In accordion" option for product details, plus the **Specifications table** (product attributes table) for dimensions
9. Below the fold: **Complete the look** (Accessory products) and **You may also like** (Alternative products), both native product fields

Photos per product: 1 studio front (1:1), 1–2 angles or details, 1 lifestyle in a room, and 1 scale shot (in hand or next to a known object). Avoid video unless it is short and silent.

## 11. Seasonal campaign calendar (Kuwait)

| Campaign | Live on site | Homepage treatment | Panel colour |
|---|---|---|---|
| Winter | Nov–Feb | Hero | Beige |
| National Day (25 Feb) and Liberation Day (26 Feb) | Mid–late Feb | Seasonal tile, then the banner for one week | Charcoal (no flag colours on the whole site; use flag imagery in photos only) |
| Ramadan | 3 weeks before, and through the month | Hero + seasonal banner + mega menu image | Deep olive |
| Girgian (mid-Ramadan, 14–15) | 10 days before | Seasonal tile then banner | Beige |
| Eid al-Fitr / Eid al-Adha | 2 weeks before | Hero (gifting) | Charcoal |
| Summer | Jun–Aug | Hero (outdoor, travel) | Beige |
| Back to school | Aug–Sep | Seasonal tile (kids, lunchboxes) | Olive |

Every campaign uses **the same blocks with different photos and text**, so staff only swap images. Create one product tag per campaign (Ramadan 2027, Girgian…) and link banners to `/shop?tags=<id>` or to a dedicated eCommerce category.

## 12. Mobile shopping experience

- **Compact header**: one 48 px icon row plus a 44 px search bar that's always visible. Visitors arriving from Instagram, TikTok, Snapchat or WhatsApp land on product pages, so the search bar and cart must always be reachable (fixed header).
- **Two-column grids** everywhere (shop option "Mobile: 2 columns"; dynamic blocks show 2 on mobile).
- **Touch targets** of at least 44×44 px: icon buttons, size pills and quantity buttons.
- **Banners**: separate mobile versions. Duplicate the hero, crop it 4:5, and use the block's "Visibility" option to show one version per device. Keep the text outside the image so it stays translatable and readable.
- **Minimal scrolling**: the hero, a trust line and categories within the first two screens. On product pages the price and Add to cart sit above the fold (image size "Medium" on mobile).
- **Fast images**: upload at the sizes in section 14. Odoo serves resized images and can convert uploads to WebP in the media dialog (Image › Format option), so use it.
- **Checkout**: guest checkout, no account required (Website settings › Customer accounts › "Optional"); phone and email fields only; KNET as the first payment method.
- **How in Odoo**: the editor has a mobile preview toggle (phone icon). Every block has "Visibility" for desktop and mobile, and columns can be re-ordered on mobile per row. Check each page in the mobile preview before saving.

## 13. Kuwait localisation

| Need | How | Type |
|---|---|---|
| Arabic + English, RTL | `ar_001` is already active; RTL switches automatically. Translate every page with the editor's "Translate" mode. Translate product names, descriptions and categories in the back office (each field has a language selector) | N, C |
| Arabic font | Odoo applies one font family to every language. Done in Phase 1 with the small module `afkary_website_theme`: Arabic pages switch to self-hosted IBM Plex Sans Arabic, and letter-spacing and uppercase are removed | small X (done) |
| KWD with 3 decimals | Set the website's company to the KWD company (or set Settings › Currency = KWD and a KWD pricelist on the website). KWD in this database already has 3 decimals (rounding 0.001). Remove the USD/EUR currency switch | C |
| "KD" placement | The symbol and its position (after the amount) are set on the currency. The symbol field is **not translatable**: one symbol shows in both languages. Phase 1 uses "KD" (in Arabic pages it displays as "KD 4.750" because of right-to-left order). Showing "د.ك" only in Arabic would need custom work | C |
| KNET, Visa, Mastercard | **Amazon Payment Services** (`payment_aps`, ships with Odoo 20) includes KNET (KWD), Visa, Mastercard and Amex. Needs a merchant account with APS | M (official) + contract |
| Apple Pay | Not offered by APS in Odoo's integration. Odoo's Apple Pay integrations (Stripe, Mollie) don't serve Kuwaiti merchants. Use a Kuwait gateway with an Odoo connector (e.g. Tap Payments or MyFatoorah: third-party apps; verify Odoo 20 support before buying), or launch without Apple Pay | X |
| Cash on delivery | Native **Cash on Delivery** payment option (delivery app), offered only with delivery methods that allow it. Odoo switches "allow cash on delivery" off whenever a method's provider type is changed: re-tick it | C |
| Governorates | The six Kuwait governorates are already loaded as country states (Al Asimah, Hawalli, Farwaniyah, Mubarak Al-Kabeer, Ahmadi, Jahra). Mark State as required on Kuwait | C |
| Governorate names | Odoo can't translate state names, so Phase 5 renames them bilingually ("Hawalli · حولي") | C (done) |
| Area selection | Areas are cities (Contacts › Configuration › Cities) linked to each governorate, with **Enforce Cities** ticked on Kuwait. **Correction:** Odoo 20 only shows the dropdown at checkout for Brazil, Chile, Peru, Colombia and Taiwan, so the small module `afkary_website_checkout` adds Kuwait (done in Phase 3, 110 areas loaded) | C + small X (done) |
| Block / Street / Avenue / House | Form labels can't be changed in the editor. `afkary_website_checkout` relabels them (EN/AR): Governorate, Area, "Block, street, avenue", "House / building, floor, apartment", with examples. ZIP hidden by setting Kuwait's Zip to "Not applicable". Separate Block/Avenue/PACI fields would still need more custom work | C + small X (done) |
| Delivery charges by area | `delivery` (installed): one shipping method per zone, using **States** (governorates) or zip prefixes, a fixed price and **"Free if order amount is above [X] KD"** | C |
| Delivery estimate / time slots | Native **Estimated Delivery** on each delivery method (lead days + range, on a working-days calendar), shown at checkout. Time-slot booking needs custom work | N / X |
| WhatsApp | Native **WhatsApp** block (floating chat) plus a wa.me link in the footer. Odoo's WhatsApp Business API messaging is Enterprise-only, so don't plan on automated WhatsApp order notifications in Community | N / X |

## 14. Photography and image specification

Style: soft daylight from one side, warm white balance (~5200 K), neutral ground (#F3EEE6 sweep for studio, ivory and beige interiors for lifestyle). The same camera height and angle for each category. No harsh shadows, no props competing with the product, styling in Afkary palette tones. Lifestyle images use real Kuwaiti home contexts: majlis/diwaniya seating, iftar table, balcony in the evening.

| Slot | Upload size (px) | Ratio | Notes |
|---|---|---|---|
| Hero desktop | 1600×1000 (2400×1500 for retina) | 16:10 | Subject on the right, quiet left third |
| Hero mobile | 1080×1350 | 4:5 | Subject centred; no text in the image |
| Category card | 800×1000 | 4:5 | Same background tone for all six |
| Product (all) | 1600×1600 | 1:1 | Product fills 75–80% of the frame, ivory/white background |
| Product lifestyle | 1600×1600 | 1:1 | Same ratio so the gallery doesn't jump |
| Seasonal banner | 1200×800 | 3:2 | |
| Campaign tiles | 960×540 | 16:9 | |
| Shop by room large / small | 1200×1200 / 800×600 | 1:1 / 4:3 | |
| Promo banner | 1200×800 | 3:2 | |
| Mega menu image | 600×600 | 1:1 | |
| Logo | SVG, or PNG 360×80 | — | Light and dark versions (footer) |
| Favicon | 512×512 PNG | 1:1 | |
| Social share (OG) | 1200×630 | 1.91:1 | Set per page in Promote › Optimize SEO |

File rules: JPEG or WebP, under 250 KB per product image and under 400 KB for the hero. File names in English kebab-case (`ribbed-ceramic-vase-sand.jpg`).

## 15. Shopping cart and checkout

- **Cart**: after Add to cart, Odoo 20 keeps the shopper on the page and shows a cart notification, so browsing continues. Confirm the behaviour in your editor; I found no separate "go to cart" setting in this version. Fill in **Accessory products** on products: the cart page lists them as suggestions (native "Accessory Products in my cart").
- **Free delivery nudge**: native "Free if above" on the shipping method shows free shipping once the threshold is reached. A live "spend X KD more" progress bar is **not native** (X, small custom snippet), so put the threshold in the announcement bar instead.
- **Checkout steps**: Address → Delivery → Payment (Odoo's 3-step flow). Turn on **Guest checkout**. In the address form ask for name, phone, email, governorate, area, street block and house. Hide company and VAT fields (Website settings).
- **Payment order**: KNET, then card, then cash on delivery (if offered). Show payment marks in the footer and on the payment step.
- **Promo codes and gift cards**: need **M** `website_sale_loyalty` (official, free). Use it for "WELCOME10" first-order codes, Eid gift cards and buy-X-get-Y.
- **Abandoned cart emails (N)**: Website settings › "Automatically send abandoned checkout emails" with the delay in hours (customer must have an email address).
- **Order confirmation**: bilingual email template (translate the template in Arabic).

## 16. Conversion strategy (all maintainable in standard Odoo)

| Goal | Action | Type |
|---|---|---|
| Product discovery | Mega menu; product tags for Room and Occasion; search suggestions (native autocomplete with images and prices: header search options) | N |
| Add-to-cart rate | 4–5 consistent photos; variant pills; Buy Now; delivery box on every product page; reviews via Ratings | N |
| Checkout completion | Guest checkout, KNET first, clear delivery fee before the payment step, WhatsApp button on checkout | N, C |
| Average order value | Free delivery threshold; "Complete the look" accessories; cart suggestions; bundles as kit products (`website_sale_mrp` is installed) | N |
| Cross-sell / upsell | Accessory products (cross-sell) and alternative products (upsell, a higher-priced alternative) | N, C |
| Retention | Newsletter (M `website_mass_mailing`), checkout newsletter tick box (M `website_sale_mass_mailing`), abandoned cart emails, wishlist | N, M |
| Trust | Real store addresses, policies one click from every page, payment marks, Arabic parity, real photos of the stores | C |
| Repeat purchase | Loyalty points or "next order" coupons (M `website_sale_loyalty`), seasonal campaign emails | M |

## 17. Performance and SEO

- **Images**: sizes from section 14; WebP via the media dialog; lazy loading is native.
- **Scripts**: avoid the Embed Code block and third-party widgets except analytics. Use Website settings › Google Analytics / Tag Manager fields rather than pasted scripts. No animation options on blocks ("Animation: None").
- **SEO titles**: `Product name – type – Afkary Kuwait` (e.g. "Ribbed ceramic vase, sand – Home décor – Afkary Kuwait"). Write the Arabic title separately in the Arabic version (Promote › Optimize SEO in each language).
- **Meta descriptions**: 140–155 characters, with benefit + delivery ("…Delivery across Kuwait, pay with KNET.").
- **URLs**: Odoo builds `/shop/<slug>` and `/shop/category/<slug>` from names; set clean English names for the slugs. Arabic pages live under `/ar/...` automatically, with hreflang tags.
- **Alt text**: every image (the media dialog's "Description" field), in both languages.
- **Category SEO**: 60–120 words of intro text per category (shown in the category header) plus its own meta title and description.
- **Accessibility**: all text pairs in the palette pass WCAG AA (section 4); never put text on taupe; keep a visible focus outline; buttons at least 44 px tall.
- **Sitemap and robots**: native (`/sitemap.xml`). Submit to Google Search Console.

## 18. Odoo block mapping (summary)

| Section | Odoo 20 block or feature | Type |
|---|---|---|
| Announcement bar | Announcement Scroll block in the header area | N |
| Header with search | Header template "Sales" / "Search" | N |
| Mega menu | Menu › Mega Menu (Thumbnails, Multi-menus, Images subtitles…) | N |
| Hero | Image - Text / Banner / Cover, with device visibility | N |
| Trust strip | Key benefits / Features | N |
| Shop by category | Categories Showcase / Banner Categories / Category list (dynamic) | N |
| New arrivals | Products (dynamic, grid), "Newest" | N |
| Best sellers | Products (dynamic, carousel), "Best selling" | N |
| Seasonal banner | Collection Banner / Image - Text | N |
| Shop by room | Images Mosaic / Bento grid / Image gallery | N |
| Promo banner | Image - Text / Banner | N |
| Newsletter | Newsletter block | M `website_mass_mailing` |
| Footer | Footer template "Links" / "Mega links" | N |
| WhatsApp | WhatsApp block | N |
| Shop filters and sorting | Shop page options, product attributes, ribbons | N, C |
| Product page | Product page options (Buy Now, Ratings, Zoom, accordion, thumbnails) | N |
| Payments | Amazon Payment Services (KNET/Visa/MC), Custom (COD) | M + contract |
| Delivery zones | Shipping methods by governorate, free above X | C |
| Areas dropdown | Enforce Cities + area data | C |

## 19. Needs additional modules or custom development

| Feature | Option | Effort |
|---|---|---|
| Apple Pay | Third-party Kuwait gateway connector (Tap, MyFatoorah) | Buy/verify, 1–2 days setup |
| Arabic-only font (separate from English) | `custom_addons/afkary_website_theme` (built in Phase 1) | Done |
| Products grid block in all browsers | Same module (Phase 4): Odoo 20 sets the grid's columns with typed CSS `attr()`, which only recent Chrome/Edge support; elsewhere the grid collapses to one column | Done |
| Arabic for Odoo 20 phrases left untranslated upstream (wishlist, specifications, cart, confirmation, account and order pages, password-reset email) | `custom_addons/afkary_website_arabic`: only an `i18n/ar.po` (93 phrases, Phase 5). Uninstall once Odoo's own Arabic catches up | Done |
| Kuwait Area dropdown and address labels | `custom_addons/afkary_website_checkout` (built in Phase 3) | Done |
| Separate Block / Avenue / PACI address fields | Custom module extending the address form | 1–2 days |
| Delivery time slots / same-day cut-off (the estimated delivery date is native) | Custom module | 2–4 days |
| "Spend X KD more for free delivery" progress bar in the cart | Custom snippet | 0.5–1 day |
| Automated WhatsApp order notifications | Enterprise WhatsApp app or a third-party connector | — |
| Promo codes, gift cards, loyalty | `website_sale_loyalty` (official) | Install + configure |
| Newsletter | `website_mass_mailing` (installed on the scratch DB in Phase 4; sign-ups go to the "Newsletter" mailing list) | Install |
| Product reviews moderation | Native ratings (chatter-based); no photo reviews | — |

## 20. Implementation plan

**Phase 1: Foundations (week 1)**
1. Back up the database. Switch the website company and currency to KWD; set the currency symbol "KD" / "د.ك"; remove the currency selector.
2. Archive demo products, demo categories and demo attributes. Delete demo pages and menus.
3. Website settings: name "Afkary", logo, favicon, default language, Arabic language, social links, Google Analytics.
4. Theme: colours (section 4), fonts (section 5), button style (4 px radius, padding), header template, footer template.

**Phase 2: Catalogue (weeks 1–2)**
5. eCommerce categories (with images and intros), product tags (Room, Occasion, Campaign), attributes (Colour as swatch, Size as pills, Material), ribbons.
6. Import products with Arabic translations, descriptions, dimensions, accessory and alternative products, and 1:1 photos.

**Phase 3: Commerce setup (week 2)**
7. Shipping methods per governorate with the free-delivery threshold; Kuwait country: state required, Enforce Cities, area list.
8. Payment: APS sandbox (KNET, cards), then production keys. Cash on delivery if offered.
9. Checkout: guest checkout, field visibility, abandoned cart emails, terms acceptance.

**Phase 4: Pages (weeks 2–3)** (done on the scratch DB: `scripts/afkary_website_phase4.py`)
10. Homepage, block by block (section 7), using the prototype as reference.
11. Shop page and product page options (sections 9 and 10). Save the delivery box as a custom snippet.
12. Static pages: About, Stores (with map), Delivery, Returns & exchanges, FAQ, Privacy, Contact. **Terms** is Odoo's own `/terms` page: it shows the company's Default Terms & Conditions (Settings › Invoicing › Customer Terms & Conditions, "Add a link to a Web Page"), the same text printed on quotations and invoices.
13. Mega menus.

**Phase 5: Arabic and QA (week 3)** (done on the scratch DB: `scripts/afkary_website_phase5.py` + `afkary_website_arabic`; real-device and KNET sandbox tests still to do)
14. Translate all pages, menus, blocks, emails and SEO fields. Check RTL on every page.
15. Mobile preview pass on every page; real-device tests (iPhone Safari, Android Chrome).
16. Test orders with KNET (sandbox), card and COD; check confirmation emails in both languages.

**Phase 6: Launch (week 4)**
17. Launch checklist (below), go live, then monitor Analytics and the abandoned-cart rate weekly.

## 21. Launch checklist

- [ ] No demo products, demo text, "My Company", "+1 555…" or example emails anywhere (check the footer, contact page and emails)
- [ ] Prices show in KWD with 3 decimals on shop, product, cart, checkout and emails
- [ ] KNET, Visa and Mastercard: one successful live transaction each, then refunded
- [ ] Delivery fee correct for each governorate; the free threshold works
- [ ] Area dropdown complete; address fields readable by your drivers
- [ ] Arabic: every page, menu, button, product and email translated; RTL correct; no letter-spaced Arabic
- [ ] Mobile: header, search, filters, product page, cart and checkout tested on real phones
- [ ] WhatsApp button opens the right number with an AR/EN greeting
- [ ] Policies published and linked: Delivery, Returns & exchanges, Privacy, Terms
- [ ] Payment marks shown only for methods actually live (remove "Apple Pay" if not integrated)
- [ ] SEO title, description and OG image on the homepage, categories and top 50 products, in both languages
- [ ] Alt text on all banner images
- [ ] Images under the size limits; homepage loads in under 3 s on 4G (PageSpeed Insights)
- [ ] Google Analytics / Tag Manager and Search Console connected; sitemap submitted
- [ ] Abandoned cart emails on; order confirmation email checked
- [ ] Contact form and newsletter sign-ups deliver to a monitored inbox
- [ ] 404 page and empty search results page look right
- [ ] Favicon and logo (light and dark) correct
- [ ] Backup taken before go-live

## 22. Homepage v2: client mockups (2026-12-13)

The client supplied two mockups ("Afkary Home Décor Marketplace Homepage" for
desktop, "Afkary Mobile Home Décor Experience" for mobile). They replace the
Warm Minimal look of sections 1-8 for the header, homepage and footer.

- Module `custom_addons/afkary_website_home`: header templates (top bar,
  search, Sign In / Wishlist / Cart with labels, "All Categories" dropdown,
  mobile header), `static/src/scss/afkary_home.scss` (all `afk_*` styles,
  RTL via rtlcss, upright IBM Plex Sans Arabic for Arabic headings), photos
  cropped from the mockups in `static/img`, Arabic in `i18n/ar.po`.
- Script `scripts/afkary_website_phase6_home.py`: brown/cream palette, logo,
  free delivery over 20.000 KWD, top bar text, 8-item menu, homepage, footer,
  5 sample products from the mockup (tag "Sample data"). EN + AR.
- Keep the header on "Sales 2" in Website > Edit > Theme: the module builds on it.
- Photos come from the mockup images (about 1000 px wide), so they look soft on
  large screens. Replace them with real photos (hero 1600×1000).
- To confirm with the client: WhatsApp 1800006 (link wa.me/9651800006),
  social account links (placeholders), the 20.000 KWD threshold, category
  names (menu says Kitchenware / Gifts / Toys; categories are still
  Kitchen & Dining / Gifts & Accessories / Kids & Toys).
- Screenshots: `docs/homepage-v2/`.

## 23. Smart search (2026-12-14)

Module `custom_addons/afkary_smart_search` (depends on website_sale and website_sale_stock). It adds only what Odoo 20 lacks. Live suggestions, typo tolerance, filters, sorting and paging stay native.

**What it adds**
- Cross-language matching: a stored, normalized `afk_search_key` (trigram index) on product.template and product.public.category. It holds the EN and AR names, visible tags, the categories and their parents, SKUs and barcodes. It plugs into the native search through `search_extra` (`_search_get_detail`) and `WebsiteSale._add_search_subdomains_hook`.
- Arabic normalization in `tools/normalize.py`:
  - letter variants: أإآٱ→ا, ة→ه, ى→ي, ؤ→و, ئ→ي
  - tashkeel and tatweel are removed
  - Arabic digits become 0–9
  - the article "ال" is also tried without it
  - Latin accents are removed
- Synonyms: Website › Configuration › Search › Synonyms. Words are comma-separated, one word per term. 11 starter groups are included.
- Relevance ranking, used in the header suggestions and on /shop when no sort is chosen: exact SKU, then exact name, then name start, then word start, then contains. Ties go to the units sold in the last 90 days.
- Empty-focus panel:
  - recent searches (stored in the browser, up to 6, can be cleared)
  - popular links (Website › Configuration › Search › Popular Searches; label translatable, URL must start with "/")
  - "Best sellers" opens `/shop?order=afk_units_sold+desc`: all products, most units sold first (orders confirmed in the last 90 days, read live). The same order is in the shop's Sort By menu as "Best Selling"
  - seasonal links: a popular link can open a category instead of a URL, between two dates, optionally every year. It is hidden out of season and while the category has no published products. `scripts/afkary_website_phase7_search_links.py` creates Seasonal (always shown), Ramadan & Eid, Girgian, Eid al-Adha, National Day, Winter, Summer and Back to School with the dates of section 11. **Ramadan, Girgian and Eid dates are 2027 estimates: update them every year**
  - trending terms (searched at least 3 times in 30 days, with results; parameter `afkary_smart_search.trending_min_count`, 0 turns it off)
  - top categories
- A clear (×) button, a back button in the mobile full-screen search, ARIA combobox attributes, and a 250 ms typing delay.
- Suggestion rows show the crossed-out old price and an "Out of stock" label.
- Analytics in Website › Reporting › Searches (list, pivot and graph, with a "No results" filter). It stores the term, language, website and result count only. Rows are kept 365 days (autovacuum). Bots and /shop/reload are not logged.
- The /shop "no results" page shows popular searches and categories.
- On install, the header search scope becomes "products" (Enter opens /shop with its filters) and the suggestion limit becomes 8.

**Responsive layouts (2026-12-15)**. These are separate designs per device, not the desktop layout shrunk:
- **Phone (under 768 px):** the full-screen search with a back button. Categories appear as a scrolling chip row. Products are a one-column list with 64 px photos, the name on up to 2 lines and a 15 px bold price on its own line. A sticky "See all results (N)" button sits at the bottom. All touch targets are at least 44 px, and the input text is 16 px (no iOS zoom). The "N result(s)" text inside the search button is hidden.
- **Tablet (768–1199 px):** a full-width dropdown with wrapping category chips on top, products in a two-column card grid (72 px photos) and a "See all" button at the bottom right. The empty-focus panel has two columns.
- **Desktop (1200 px and up):** a two-pane dropdown, 54rem wide, wider than the input. Categories with their path are listed on the left and a two-column product grid (80 px photos) is on the right, with a "See all results" text link. The empty-focus panel shows one column per group. The dropdown is shifted to stay inside the window.
- The smart search draws its own dropdown (`.afk_ss_menu`, data requested with `renderTemplate: false`) because website's `SearchBarResults` interaction clamps any `.o_dropdown_menu` to the input width and flipped it above the input in the phone modal, where the list disappeared at 360 px.
- Pressing a link inside the dropdown keeps the focus in the input (mousedown `preventDefault`), so the click lands on Safari and iOS.
- Screenshots: `docs/smart-search/{en,ar}_{p360,t768,d1366}_{panel,results}.png`.

**Install / update**
`cd ~/odoo20 && source venv/bin/activate && python odoo/odoo-bin -c odoo.conf -d DB -i afkary_smart_search --stop-after-init --http-port=8070` (use `-u` to update). Restart the running server afterwards.

**Tests**
`--test-tags /afkary_smart_search` runs 35 tests:
- normalization
- EN↔AR on both sites
- spelling variants
- mixed-language queries
- SKU
- parent categories
- synonyms
- hidden tags and unpublished products
- special characters and empty input
- ranking
- logging and trending
- seasonal links and best sellers
- the panel route
- no cost field in the autocomplete output
- the zero-results page

Native website_sale fuzzy and sequence tests still pass.

**Status**: installed and verified on afk_web and on testdb (2026-12-14). Arabic checkout regression passed on afk_web.

**Limits**
- Synonyms match single words, not phrases.
- The key includes category names of every website, which only matters for multi-website setups.
- Best sellers count confirmed sales orders only, not Point of Sale sales.
