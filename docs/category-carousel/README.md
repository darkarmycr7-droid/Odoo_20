# Card carousels: Shop by Category, New Arrivals and Shop by Room

Module: `custom_addons/afkary_website_carousel` (depends on `afkary_website_home`). No external libraries.

## How it works
- The class `afk_carousel` on the element that directly contains the cards turns that row into a carousel.
- Installing the module adds the class to the homepage "Shop by Category" row. Nothing else in the page changes.
- Touch and trackpad use the browser's own scrolling. The script adds mouse drag, arrows and arrow keys.
- Desktop shows six cards at the original size. The row scrolls (and the arrows appear) from the seventh card on.
- It does not run inside the website editor, where the row is plain content.

| File | Role |
|---|---|
| `static/src/interactions/carousel.js` | Behaviour (reusable) |
| `static/src/scss/carousel.scss` | Scrolling, cursors, arrows (reusable) |
| `static/src/scss/shop_by_category.scss` | Desktop card width for this section only |
| `static/src/scss/shop_by_room.scss` | Same, for Shop by Room (five cards; scrolls from the sixth) |
| `static/src/scss/products.scss` | Odoo Products grid blocks (New Arrivals) |
| `static/src/xml/carousel.xml` | The two arrows |
| `static/src/builder/*` | Move / duplicate / remove a card in the editor |
| `__init__.py` | Turns the three sections on at install, puts them back on uninstall |

## Install on another database
`python odoo/odoo-bin -c odoo.conf -d DBNAME -i afkary_website_carousel --stop-after-init --http-port=8071`
Restart the server, then refresh the page with Ctrl+F5.

## Add, reorder or remove a category (staff)
1. Website > Edit, then click a category picture.
2. In the small toolbar above the card: arrows move it, the copy icon duplicates it, the bin removes it.
3. On the duplicate: Replace the picture, change "Your URL", retype the name, and update Description (alt text).
4. Save. Then switch to Arabic and use Translate for the new name.

## New Arrivals
- The block has the class `afk_products_carousel` and loads the 10 newest published products (it was 5, which just fill the row).
- Change the number in Website > Edit: click the products, open "New arrivals", then "Fetched Elements" (up to 16).
- With as many products as columns, or fewer, nothing scrolls and no arrows show.

## Reuse for another section
1. Add `afk_carousel` to the element whose direct children are the cards.
2. Give the cards a fixed width for desktop, as in `shop_by_category.scss` and `shop_by_room.scss` (five cards, 0.75rem gap):
   `.afk_rooms_row.afk_carousel > .afk_room { min-width: calc((100% - 4 * 0.75rem) / 5); }`
3. Upgrade the module with `-u afkary_website_carousel`.

Product sections (Best Sellers, Trending, Recommended...): use Odoo's "Products" **grid** block, add the classes
`afk_products` and `afk_products_carousel` to it, and fetch more products than there are columns. No other code is needed.

## Undo
Uninstall "Afkary Website Carousel" in Apps, or
`python odoo/odoo-bin module uninstall -c odoo.conf -d DBNAME afkary_website_carousel`
The classes are removed, New Arrivals goes back to 5 products, and the rows are exactly as before. Cards added meanwhile stay.
Page backups from before the change: `backups/homepage_before_carousel_*.json`.

## Testing checklist
Desktop (Chrome, Edge, Firefox, Safari), with at least seven cards:
- [ ] Cards, fonts and spacing look the same as before
- [ ] Drag left and right; a quick flick glides and rests on a card
- [ ] Releasing a drag over a card does not open it; a normal click does
- [ ] Two-finger trackpad scroll works; vertical scrolling still moves the page
- [ ] Left arrow hidden at the start, right arrow hidden at the end
- [ ] Tab reaches every card with a visible focus ring; left/right keys move between cards
- [ ] With "reduce motion" on, the row jumps instead of gliding
- [ ] /ar: starts from the right, everything mirrored

iPhone, Android, tablet:
- [ ] Swipe is smooth with momentum; the last category is reachable
- [ ] Part of the next card is visible; no arrows, no scrollbar
- [ ] Swiping up or down over the cards scrolls the page
- [ ] The page itself does not slide sideways
- [ ] Swiping past the last card does not trigger the browser's "back" (check /ar especially)
