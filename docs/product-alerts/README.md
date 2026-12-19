# Afkary Smart Product Alerts (Odoo 20)

Modules:

| Module | What it does |
|---|---|
| `afkary_product_alerts` | Everything: price drop, target price and back-in-stock alerts, price history, weekly deal digest, My Product Alerts, backend menus and analytics |
| `afkary_product_alerts_header` | Small bridge: puts the alerts bell in the Afkary Expo header (from `afkary_website_home`). Installs itself automatically when both modules are present |

No Odoo core file is changed. Everything is done with `_inherit` and xpath.

---

## 1. Installation

```bash
cd ~/odoo20 && source venv/bin/activate
# back up first
pg_dump -Fc testdb > ~/odoo20/backups/testdb_before_product_alerts.dump
python odoo/odoo-bin -c odoo.conf -d testdb -i afkary_product_alerts --stop-after-init --http-port=8070
```

Then restart the running Odoo server (`afkary_product_alerts_header` installs itself as part of the same run).

Dependencies (all standard Odoo Community): `website_sale`, `website_sale_stock`, `sale_stock`, `portal`, `mail`.

What happens at install:

* Existing Odoo "notify me when back in stock" subscriptions (`product.stock.notification`) are moved into the new alerts, so nobody loses a subscription. Odoo's own notify button is then hidden and replaced by the new popup.
* Today's website prices are recorded, as the starting point of the price history.
* Six scheduled jobs are created (see section 7).

To upgrade after a code change:

```bash
python odoo/odoo-bin -c odoo.conf -d testdb -u afkary_product_alerts --stop-after-init --http-port=8070
```

### Important for Afkary Expo: "Continue selling when out of stock"

A product only shows as **Out of stock** on the website, and back-in-stock alerts can only fire, when:

1. the product is tracked in inventory (*Track Inventory* ticked), and
2. **"Continue selling when out of stock"** is **off** (product form, *Sales* tab, *Ecommerce* section), and
3. the free quantity in the website's warehouse (Afkary Main) is 0 or less.

At the time of writing, every published Afkary product has *Continue selling* **on**, so every product counts as available and nobody can subscribe to a back-in-stock alert. Turn it off on the products where you want customers to wait for stock. Price alerts work either way.

---

## 2. Configuration

**Product Alerts → Configuration → Settings** (also under *Website → Settings*):

| Block | Setting | Default | Notes |
|---|---|---|---|
| Alerts | Price Drop Alerts | on | |
| | Back-in-Stock Alerts | on | |
| | Weekly Deal Digest | on | Customers may choose one email a week for price drops |
| | Price History Chart | on | Chart on the product page; *days shown* = 180 |
| | Bell on Product Cards | on | Homepage, shop, categories, search results, carousels |
| Channels | Email Notifications | on | Needs an outgoing mail server (*Settings → Technical → Outgoing Mail Servers*) |
| | Website Notifications | on | Bell with unread count, for customers with an account |
| | WhatsApp Notifications | off | See section 4 |
| Processing and Limits | Check Every | 15 minutes | Price/stock changes also wake the engine within a minute |
| | Minimum Price Drop (%) | 0 | 0 = any decrease |
| | Hours Between Two Alerts | 12 | Per subscription, for plain price drops |
| | Max Messages per Customer per Day | 10 | Extra alerts wait until the next day |
| | Max Followed Products per Customer | 100 | |
| | Max Subscriptions per Visitor per Hour | 20 | Rate limit against abuse |
| | Confirm Guest Emails | on | Guests click a link before their alert starts |
| | Order Attribution Window (days) | 14 | An order counts "after an alert" when placed within this time after the alert |

### Prices: what "the price" means

The engine uses exactly the price the customer sees on the product page, computed the same way as `website_sale`:

* the customer's pricelist (their own pricelist if it is available on the website, otherwise the website's default),
* the website currency (KWD),
* taxes shown as the website shows them (tax included / excluded setting, fiscal position of the customer),
* the variant (attribute price extras, variant-specific pricelist rules),
* pricelist rules with start/end dates (promotions): a promotion starting or ending is picked up automatically.

Guests are checked with the website's public pricelist. Logged-in customers always get their current pricelist, even if it changed after they subscribed.

Rules:

* **Price increases never send anything.**
* A price drop is measured against the lowest price the customer already knows (price at subscription, or the price in the last alert). So 10 → 12 → 11 sends nothing, and 10 → 8 → 9 → 8 sends only one alert.
* With a **target price**, the customer hears once when the price reaches the target. If the price goes back above it and later reaches it again, they hear again.
* A target price must be lower than the current price.

---

## 3. Email templates

**Product Alerts → Configuration → Email Templates**:

| Template | Subject |
|---|---|
| Product Alerts: Price Drop | Price Drop Alert! Your Favourite Product Is Now Cheaper |
| Product Alerts: Target Price Reached | Your Target Price Has Been Reached! |
| Product Alerts: Back in Stock | Good News! Your Favourite Product Is Back in Stock |
| Product Alerts: Weekly Deal Digest | Your Weekly Deals: Prices Dropped on Products You Follow |
| Product Alerts: Confirm Subscription | Please Confirm Your Product Alert |

Subjects can be edited per language in the template (switch language at the top of the form).

The email **design** lives in QWeb views, so it is the same in English and Arabic (Arabic emails are right-to-left automatically). To change texts or colours: **Configuration → Email Design** (views `mail_alert_frame`, `mail_product_block`, `mail_alert_body`, `mail_digest_body`, `mail_confirm_body`). Arabic texts are in `i18n/ar.po`.

Every alert email contains: product name, image, price (old/new or target), savings, a **SHOP NOW** button, a *Manage my alerts* link, an *Unsubscribe* link and a `List-Unsubscribe` header (one-click unsubscribe in Gmail / Outlook). Links go through `/product-alerts/go/<token>`, which counts clicks for the analytics.

---

## 4. WhatsApp (official WhatsApp Business Platform only)

Only Meta's official **Cloud API** is used, with approved template messages. No unofficial automation.

1. In Meta Business Manager, create a WhatsApp Business account and add the business phone number.
2. Create a **System User**, give it the WhatsApp asset, and generate a **permanent access token** with `whatsapp_business_messaging`.
3. Note the **Phone Number ID** (WhatsApp Manager → Phone numbers).
4. Create these templates, each in **English (`en`)** and **Arabic (`ar`)**, category *Utility* or *Marketing*:

| Template name | Body variables | Example (en) |
|---|---|---|
| `afkary_price_drop` | {{1}} customer, {{2}} product, {{3}} previous price, {{4}} new price | Hello {{1}}, good news! {{2}} is now {{4}} (was {{3}}). |
| `afkary_target_price` | {{1}} customer, {{2}} product, {{3}} target price, {{4}} current price | Hello {{1}}, {{2}} reached your target price of {{3}}: now {{4}}. |
| `afkary_back_in_stock` | {{1}} customer, {{2}} product, {{3}} current price | Hello {{1}}, {{2}} is back in stock at {{3}}. |

   Each template has one **URL button** "Shop now" (Arabic: "تسوّق الآن") with a **dynamic** URL:
   `https://<your website domain>/product-alerts/go/{{1}}`.
   Optional: an **image header** (then tick *Templates Have an Image Header* in the settings).

5. In **Settings → WhatsApp**, fill *Phone Number ID*, *Access Token*, the template names (if different) and turn on *WhatsApp Notifications*.

Customers only receive WhatsApp messages if they typed their number **and** ticked "I agree to receive these product alerts on WhatsApp" (the consent date is stored). Rate limits and temporary Meta errors are retried automatically; permanent errors are shown in *Notification History → Failed*.

---

## 5. Where things are

**Website**

* Product page: *Notify Me About Price Drops* (with optional target price), *Notify Me When Available* when the variant is out of stock, *Price history* chart.
* Bell on product cards (shown on hover; always visible on phones).
* Popup "Stay Updated on This Product": both alerts, target price, weekly digest option, email for guests, optional WhatsApp.
* Header bell with unread count (desktop, logged-in customers).
* **My Account → My Product Alerts** (`/my/product-alerts`): filters *All, Price Drop, Back-in-Stock, Target Price Reached, Active*; per alert: current price, price at subscription, target (editable), availability, pause / resume, weekly digest / instant, remove, add to cart, view product.
* Guests manage their alerts from the link in each email (`/product-alerts/manage/<token>`), without an account. When a guest later creates an account with the same email, their alerts move to the account.

**Backend: Product Alerts menu**

* *Analytics*: active subscriptions, customers following, price drop / back-in-stock alerts, notifications sent this month, clicks, orders after an alert (with amount), failed notifications, most followed products, highest back-in-stock demand. Every tile opens the matching list.
* *Alert Subscriptions*: all, by product, price drop, back in stock (list, pivot, graph).
* *Notification History*: all, pending, failed (retry / cancel), weekly digests, website price history.
* *Configuration*: settings, email templates, email design.
* Product form: smart buttons *Alerts* and *Price History*.

**Access rights** (*Settings → Users*, privilege *Product Alerts*):

* *User*: sees subscriptions, history and analytics.
* *Administrator*: also edits, retries, cancels and changes settings. Website designers get it automatically.
* Customers only see their own alerts (record rules). Guests only reach their alerts through signed links.

---

## 6. Security and privacy

* Customers see only their own alerts; tokens are random (32 characters) and links are signed.
* Guest emails are confirmed before any alert is sent (setting).
* Rate limit per visitor (IP is stored only as a salted hash) and per session; hidden honeypot field against bots.
* Unsubscribe pages need a click (POST), so email scanners can't unsubscribe people by opening links.
* Click tracking ignores known bots and link scanners.
* Blacklisted emails (Odoo mail blacklist) never receive alerts.
* The popup and API never show another customer's data, and never reveal whether an email is registered.

---

## 7. Background engine

| Scheduled job | Default | Does |
|---|---|---|
| Product Alerts: check prices and availability | every 15 min | Checks alerts marked "needs check" (price/stock changed) plus a full re-check every 6 h, in batches of 200 |
| Product Alerts: send notifications | every 10 min | Sends emails / WhatsApp, retries failures (15 min, 1 h, 4 h, 12 h, 24 h; at most 4 tries) |
| Product Alerts: weekly deal digest | Thursday 07:00 UTC (10:00 Kuwait) | One email per customer with all the week's price drops |
| Product Alerts: record website price history | daily | Records website prices (only changes are stored) |
| Product Alerts: clean up | daily | Removes unconfirmed guest alerts after 7 days, old history |

Event triggers: changing a product price, variant extra price or pricelist rule, a customer's pricelist, or a stock move being done or cancelled marks the affected alerts and wakes the check job within a minute. No full-table scans on every change.

Duplicate safety:

* one subscription per customer (or guest email), product, variant and type (database unique index);
* one notification per event and channel (database unique index), so a crash or a second worker cannot send the same alert twice;
* a failed email is retried by re-queueing the **same** message, never by creating a second one.

---

## 8. Testing

### Automated tests

```bash
cd ~/odoo20 && source venv/bin/activate
python odoo/odoo-bin -c odoo.conf -d <test database> --test-tags afkary_product_alerts --stop-after-init --http-port=8072
```

Run them on a copy of the database, with no other Odoo server using it. 23 tests, about 5 seconds:

| Spec scenario | Test |
|---|---|
| 1. Price drop: exactly one email | `test_01_price_drop_sends_exactly_one_notification` |
| 2. Target price reached | `test_02_target_price_reached`, `test_02b_target_must_be_below_current_price` |
| 3. Back in stock | `test_03_back_in_stock`, `test_03b_cannot_wait_for_an_available_product` |
| 4. Unsubscribe | `test_04_unsubscribe_stops_everything` |
| 5. Several customers on one product | `test_05_each_customer_gets_their_own` |
| 6. Price increase: nothing sent | `test_06_price_increase_sends_nothing` |
| 7. In stock but not sellable online / other warehouse | `test_07_in_stock_but_not_sellable_online` |
| 8. Email failure: retry, no duplicate | `test_08_email_failure_retries_without_duplicates`, `test_08b_permanent_failure_and_max_attempts`, `test_08c_duplicate_event_is_rejected` |
| 9. Variant-specific alerts | `test_09_variant_specific`, `test_10_any_variant_subscription` |
| Price = product page price (pricelist, variant) | `test_price_matches_website_combination_info` |
| Customer-specific pricelist | `test_customer_specific_pricelist` |
| Availability rules | `test_availability_rules` |
| Weekly digest | `test_11_digest_groups_price_drops` |
| Others | resubscribe, clicks and order attribution, settings switches, portal access rules, WhatsApp payload |

### Manual test checklist

1. Product with *Track Inventory* on, *Continue selling* off, 0 in stock: the product page shows *Notify Me When Available*.
2. As a guest, subscribe to both alerts with a target price → "Check your inbox" → confirmation email → click → alert active.
3. Lower the price in the backend (or add a pricelist rule) → within ~1 minute (or *Check Now* on the subscription) a notification is created → email sent by the mail queue.
4. Set the price higher → nothing sent.
5. Receive stock in Afkary Main (Inventory → receipt, validate) → back-in-stock email.
6. My Account → My Product Alerts: edit the target, pause, switch to weekly digest, remove.
7. Email unsubscribe link → confirm → no more emails.
8. Switch the website to Arabic and repeat 2: popup, pages and emails in Arabic, right-to-left.
9. Product Alerts → Analytics: figures match.

---

## 9. Files

```
afkary_product_alerts/
  models/pricing.py           website price + availability (same rules as website_sale)
  models/product_alert.py     subscriptions, engine, settings, dashboard data
  models/notification.py      notifications, sending, retries, digest, clicks, orders
  models/price_history.py     website price history
  models/whatsapp.py          WhatsApp Cloud API adapter
  models/hooks.py             event triggers (prices, pricelists, stock, orders, mail results)
  controllers/main.py         popup API, confirm / unsubscribe / manage / click routes
  controllers/portal.py       My Product Alerts
  data/                       scheduled jobs, email design, email templates, portal card
  views/                      backend views, menus, settings, website and portal templates
  static/src/interactions/    popup, price history chart, My Product Alerts page
  static/src/backend/         analytics dashboard
  i18n/ar.po                  Arabic
  tests/                      automated tests
afkary_product_alerts_header/  header bell for the Afkary header
```
