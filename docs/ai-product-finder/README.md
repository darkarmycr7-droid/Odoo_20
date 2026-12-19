# AI Product Finder

Module: `custom_addons/afkary_ai_product_finder`. Needs `afkary_smart_search` and `website_sale_stock`.

## How it works

1. The customer writes a message.
2. The message becomes a structured request (product, colour, size, budget, quantity...). Claude does this
   when it is set up; otherwise built-in English and Arabic rules do.
3. Odoo searches, prices, checks stock and fills the cart. Replies are fixed sentences filled with Odoo data,
   so the AI cannot invent a product or a price.

Sent to the AI: the message, the category and attribute names, and, in a follow-up, the previous request and the names
of up to 12 products on screen. Never sent by the module: prices, stock, the customer's account, the product list.
The customer's message is sent as typed, so it holds whatever they choose to write.

## Install

    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin -c odoo.conf -d testdb -i afkary_ai_product_finder --stop-after-init --http-port=8072

Restart the main server, then Website > Configuration > Settings > **AI Product Finder** (company "Afkary Expo")
and tick the box. The button is hidden until then.

### Turn the AI on

1. `pip install anthropic` in the venv, then restart the server.
2. Create an API key in the Claude Console (platform.claude.com) and enter it in the settings, with provider "Claude (Anthropic)".
3. Save, then "Test the connection".

The key is stored on the website record, readable by administrators only, and is included in database backups.

## Turning it on or off

Website > Configuration > **AI Product Finder** lists every website with its own switch. It saves at once.
(Settings also has the switch, but opens on the website of the current company, often "My Website 2":
choose "Afkary Expo" in the yellow bar first.)

## Settings

| Setting | Meaning |
|---|---|
| Provider | "No AI" uses the built-in rules only |
| Model | Empty means `claude-opus-5-5`. `claude-sonnet-5-5` and `claude-haiku-5-5` cost less |
| Requests per day | Past it, the rules answer until midnight UTC. 0 means no limit |
| Maximum products | Per search, shown 4 at a time |
| Relevance threshold | 30 by default. 41 ignores words found only in descriptions; 61 also ignores categories and attributes |
| Recommendations | Popular products when nothing matches, accessories after an addition |
| Conversation memory | Allows "only the blue ones" |
| Texts | Welcome message and suggested questions, in each language |

If the AI refuses the key, is down or is slow (15 s), the rules answer and it is left alone for 1 to 10 minutes.
With Opus and Sonnet models, a request declined by one model is retried by another one on Anthropic's side (`fallbacks`).

## Reports

Website > Reporting > AI Product Finder. Messages are kept a year without identity; phone numbers and emails are removed.
Conversion rate = conversations with a product added and the order confirmed / all conversations.

## Good to know

- Results are as good as the product data: fill in colours and sizes as attributes, and synonyms in
  Website > Configuration > Search > Synonyms.
- "Frequently bought together" needs two orders holding both products in the last year.
- Combo products are opened on their page instead of being added directly.

## Add another AI provider

Inherit `afkary.ai.provider`, add it to `_get_providers`, and write
`_interpret_<code>(website, message, context, instructions)` returning a dictionary that follows
`tools/intent.py: json_schema()`. Raise `ProviderError` on failure. Nothing else changes.

## Tests

    python odoo/odoo-bin -c odoo.conf -d COPY_OF_DB -u afkary_ai_product_finder --test-tags /afkary_ai_product_finder --stop-after-init --http-port=8072
