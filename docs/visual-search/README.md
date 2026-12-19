# Visual Product Search

Module: `custom_addons/afkary_visual_product_search`. Needs `afkary_ai_product_finder`, `afkary_smart_search`,
`website_sale` and `website_sale_stock`.

![Upload window](desktop-dialog.png)
![Results](desktop-results.png)

## What the customer sees

A camera button in every product search bar (header, phone search screen, shop page) opens
**Find Products Using an Image**: upload a photo (button or drag and drop) or take one with the camera, check
the preview, optionally pick **Find similar products** / **Find the exact product** and add words
("in black, under 10 KWD", "cheaper", "same brand", also in Arabic), then **Search**.

The results page, **Products Similar to Your Image**, shows:

- what was seen in the photo (kind of object, closest shop category, main colour, material, shape). This is
  labelled as an estimate. Product facts on the cards always come from Odoo.
- up to 8 products, then **Load More**. Each card has the image, name, variant, price, old price, brand,
  stock, rating, **View Product**, **Add to Cart** (or **Choose options** when the customer must choose) and an
  estimated match ("Looks identical", "Very similar" or "Similar", with a percentage).
- filters (availability, category, brand, colour, price, attributes) and a "refine with words" box. Both
  work on the same search, without uploading again.
- when nothing fits: "We couldn't find a suitable product for this photo." with a normal search for what was
  recognised (for example "Pen"). When only similar products exist: "We couldn't find an exact match, but here
  are some similar products you may like." Unrelated products are never shown to fill the page.

On phones the window is a bottom sheet. "Take a Photo" opens the phone camera. On computers it uses the
webcam when the browser allows it, otherwise a file picker.

![Phone](phone-dialog.png) ![Arabic results](phone-results-ar.png)

## How it works

1. **Indexing (in advance, in the background).** Every image of every published, sellable product is
   indexed: main image, gallery and variant images. Each image is turned into a 512-number "embedding" by the
   **CLIP ViT-B/32** image model, which runs on this server with ONNX Runtime. Its main colour is measured on
   the pixels, and the product's name and categories are encoded with the same model's text half. The results
   are stored in `afkary.visual.index`. A product change (image, publish, name, category) re-queues that
   product. Unpublished or archived products leave the index.
2. **A search.** The photo is checked, reduced to 640 px and turned into an embedding (about 0.2 s). It is
   compared with all indexed images held in memory (a few milliseconds for thousands of images). It is
   also compared with about 95 kinds of objects ("chair", "vase", "pen", "cat"...) to know what it shows.
3. **Keeping only what makes sense.** A product is kept only when it looks similar **and** is the same kind of
   object. If the photo shows something the shop does not sell (a pen, a cat, a landscape), nothing is
   shown. "Exact" means the photo is almost the same as one product image and closer to it than to any other.
4. **Odoo decides the rest.** Visibility (website, published, company, access), pricelist price and currency,
   taxes display, discounts, stock and variants are read from Odoo for each request. The engine only proposes
   product ids.

The photo itself is never stored. The search record keeps the embedding and what was seen for 24 hours,
so that filters and Load More work, then only the anonymous statistics remain. Those are deleted after a year.

## Install

1. Python packages (already done on this machine: numpy 2.5.5, onnxruntime 1.32.0):

       cd ~/odoo20 && source venv/bin/activate
       pip install numpy onnxruntime

2. Model files (already done here, about 600 MB): the ONNX export of CLIP ViT-B/32 by Xenova on Hugging Face
   (MIT licence), in `~/odoo20/ai_models/clip-vit-base-patch32/`:

       mkdir -p ~/odoo20/ai_models/clip-vit-base-patch32 && cd $_
       base=https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main
       for f in config.json preprocessor_config.json tokenizer.json vocab.json merges.txt; do curl -LO $base/$f; done
       curl -L -o vision_model.onnx $base/onnx/vision_model.onnx
       curl -L -o text_model.onnx $base/onnx/text_model.onnx

   Another folder can be set in the settings. It must be readable by the user running Odoo.

3. Install the module and restart the server:

       cd ~/odoo20 && source venv/bin/activate
       python odoo/odoo-bin -c odoo.conf -d testdb -i afkary_visual_product_search --stop-after-init --http-port=8070

4. Indexing starts on its own within a minute of the restart (about 15 s for this catalogue). The camera
   button appears once at least one image is indexed.

Server memory: about 600 MB more per Odoo worker that has served a photo search (the image model). The text
model is loaded only while indexing. With several workers, plan RAM accordingly.

## Settings

Website > Configuration > Settings > **Visual Search**. Settings are per website: choose **Afkary Expo** in the
website bar at the top of Settings first. Shortcut: Website > Configuration > Visual Search > Settings.

| Setting | Default | Meaning |
|---|---|---|
| Visual Search | on | Shows the camera button and the page |
| Upload / Camera | both on | Which ways of giving a photo are offered |
| Product Image Index | | Counts, last run, failed images; "Index new images now", "Rebuild the index", "Indexed images" |
| Image Model / Folder / Batch size | CLIP ViT-B/32, `~/odoo20/ai_models`, 16 | The local model. Changing it rebuilds the index |
| AI Provider / API key / Model | Local only | Optional Claude description of the photo (below) |
| Minimum match score | 45 | Products with a lower estimated match are not shown |
| Exact match similarity | 88 | From which similarity a product is "the same product" |
| Maximum results | 48 | Products kept per search (8 to 96) |
| Maximum photo size | 8 MB | Larger uploads are refused (1 to 20 MB) |
| Searches per visitor in 10 minutes | 30 | Abuse protection |

Raise the minimum score to show fewer but closer products. Lower it to show more.

### Optional: Claude for richer descriptions

The local model works alone. Claude can additionally read brands and text on packaging and describe the photo
in more detail, which helps for products with names or logos.

1. `pip install anthropic` in the venv, restart the server.
2. Settings > Visual Search > AI Provider: **Local model + Claude (Anthropic)**, enter an API key from the
   Claude Console, save, then **Test the connection**.

What is sent: the customer's photo (reduced to 768 px), their optional words, and the shop's category names.
The catalogue, prices and stock are never sent. The privacy line in the upload window then says that the photo
is analysed by the AI provider. If Claude fails or is slow, the search continues with the local model only. The
key is readable by administrators only and is never sent to the browser.

## Indexing

- Automatic: product, variant and gallery changes queue the product within a minute. A daily run catches
  anything missed (job "Visual Search: index product images").
- **Index new images now**: indexes what is waiting, right away.
- **Rebuild the index**: re-analyses every image in the background. Customers keep using the current index
  meanwhile.
- **Indexed images**: one line per image with its product, colour and status. Failed images (unreadable files)
  are listed with the error. "Index again" retries them. Each image is tried 3 times.
- Identical images are indexed once per product (Odoo copies the main image into the gallery).

## Reports

Website > Reporting > **Visual Search**:

- **Overview** for a period: searches, camera searches, exact matches, searches with no match, products opened,
  added to cart, orders and conversion, plus the most identified kinds of objects, most searched categories,
  "searched but not found" (products to consider stocking), most opened and most added products.
- **Searches**: one line per search (never the photo or the customer), with list, graph and pivot.
- **Products**: products opened or added to cart from a visual search, with the order and its status.

## Security and privacy

- Uploads are checked on their content, not the file name: JPEG, PNG or WEBP only, size limit, at least
  64 px, at most 8000 px and 40 megapixels (decompression bombs are refused), damaged files refused. EXIF
  orientation is applied, transparency becomes white.
- Photos are never written to disk or the database. They are reduced in the browser before upload (1280 px
  JPEG), and the preview shown on the results page stays in the visitor's browser tab.
- A search can be read only by the browser session that made it, on the same website, for 24 hours.
- CSRF protection on the upload; rate limiting per visitor (anonymous hash of address and browser).
- Search records are visible to website designers (Website > Reporting) and hold no personal data; e-mail
  addresses and phone numbers typed in the words box are masked before storage.
- No core file is changed; the module only extends views with xpath and models with `_inherit`.

## Testing

Automated (needs the model files and published products with images):

    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin -c odoo.conf -d testdb --test-tags afkary_visual_search --stop-after-init --http-port=8070

9 tests: upload checks (bad types, SVG with script, oversize, too small, decompression bomb, WEBP, transparent
PNG), colour detection, tokenizer, the index covers only published products, a photo of a product finds it as
exact, unpublishing removes it, random noise shows nothing, filters and words do not change the stored search.

Manual checks done on a copy of testdb (desktop 1366 px and iPhone size, English and Arabic):

| Scenario | Result |
|---|---|
| Photo of an office chair (real photo, not from the catalogue) | Office Chair Black, Conference Chair, Office Chair "Very similar"; "no exact match" message |
| Customer photo of a catalogue product (cropped, turned, recompressed), exact mode | That product first, "Looks identical"; the others "Very similar" |
| Sofa, lantern, candle, glass jar photos | The shop's sofa, lantern, candle and jar, with the right category |
| Pen, spiral notebook, cat photos | Nothing shown: "We couldn't find a suitable product" with a search for "Pen". The catalogue has no stationery |
| Marker pens among pencils | Desk Organizer and Storage Box ("Similar", 64% and 51%): the photo is mostly a pen pot |
| Blurry 120 px photo | Still finds the chairs, with lower scores |
| Blurred or very dark photo | Results plus a tip: a sharp, well-lit photo of the product alone works best |
| Desk photo + "in black under 300 KWD" | Only the black desks under 300 KD |
| Desk photo + "cheaper" / Arabic "ارخص بلون ابيض" | Only results cheaper than the closest desk / only the cheaper white ones |
| Filters (category, colour, price + in stock), Load More | Work without uploading again |
| Add to Cart from a result | Cart updated, recorded in Reports > Products |
| Text file renamed .jpg, SVG, GIF, 9 MB file, 20000×20000 PNG | Clear error messages, nothing processed |
| 35 searches in a row from one visitor | Refused after 30 with "Please wait a few minutes" |
| Another visitor using someone's search link | "This search is no longer available" |

## Limits

- The model knows common objects. It cannot read small text or brand names: Claude adds that when enabled.
- Products with no image cannot be found by photo.
- Similarity is visual: an orange chair finds the shop's chairs whatever their colour. Ask for a colour in words,
  or use the colour filter.
- "Main colour" is measured on the photo and can be wrong on busy scenes. It is then left out.
