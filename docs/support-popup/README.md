# Customer support popup (WhatsApp + call)

Module: `custom_addons/afkary_website_support` (depends only on `website`).

## Install

Back up first, then install:

    cd ~/odoo20 && source venv/bin/activate
    pg_dump -Fc testdb > backups/testdb_before_support_popup.dump
    python odoo/odoo-bin -c odoo.conf -d testdb -i afkary_website_support --stop-after-init --http-port=8070

Use `-u` instead of `-i` after changing the module. To remove it, uninstall
"Afkary Website Support Popup" from Apps; the website goes back to how it was.

## Configure

Website > Configuration > Settings > **Customer Support Popup**.

**First choose "Afkary Expo" in the website list at the top of the page.** Each website
has its own settings, and Odoo may open the page on "My Website 2".

| Setting | Notes |
|---|---|
| WhatsApp Support / Call Support | Each can be turned off. An option without a number is not shown; with no option at all, the button disappears. |
| WhatsApp number | With country code, e.g. `+965 1234 5678`. |
| Position | Bottom right or bottom left, the same in English and Arabic. |
| Visible on | All devices, computers only, phones and tablets only, hidden. |
| Popup texts | Empty = standard text, already in English and Arabic. If you write your own, use **Translate texts** to add the Arabic, otherwise Arabic visitors see the English. |
| Working hours | Optional. Shows the hours and "available now" / "closed right now". Closing after midnight works (14:00 to 01:00). Both contact options stay usable outside the hours. |

## How it behaves

- Opens only on a click. Closes with the X, a click outside, Escape, or the button.
- The button pulses gently until the visitor opens the popup once in the session.
- WhatsApp: phones open the app (`wa.me`), computers open WhatsApp Web.
- Sits above the live chat button when they share a corner, and follows it.
- Hidden behind dialogs and the cookies bar, in the website editor and in print.

## Tests

    python odoo/odoo-bin -c odoo.conf -d <copy> -u afkary_website_support --test-tags /afkary_website_support --stop-after-init --http-port=8072
