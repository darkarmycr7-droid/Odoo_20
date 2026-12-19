"""Add the "Lifestyle" card to the homepage "Shop by Category" row (EN + AR).

python odoo/odoo-bin shell -c odoo.conf -d DBNAME --no-http < scripts/afkary_add_lifestyle_card.py

Safe to run again. Cards that only repeat the card before them (same name and
link, left over from "duplicate") are removed, then Lifestyle is added last.
"""
import copy
from lxml import etree

NAME_EN, NAME_AR = "Lifestyle", "أسلوب الحياة"
IMAGE = "/afkary_website_home/static/img/cat_lifestyle.jpg"

category = env["product.public.category"].with_context(lang="en_US").search([("name", "=", NAME_EN), ("parent_id", "=", False)], limit=1)
views = env["ir.ui.view"].with_context(lang="en_US").search([("type", "=", "qweb"), ("arch_db", "like", "afk_cats_row")])
assert category and views, "Lifestyle category or homepage row not found"
for view in views:
    tree = etree.fromstring(view.arch_db)
    row = tree.xpath("//div[contains(concat(' ', @class, ' '), ' afk_cats_row ')]")[0]
    names = ["".join(card.itertext()).strip() for card in row]
    if NAME_EN in names:
        print(view.id, "already there:", names)
        continue
    card = copy.deepcopy(row[0])
    card.set("href", "/shop/category/%s" % env["ir.http"]._slug(category))
    for el in card.iter():
        for attr in [a for a in el.attrib if a.endswith(".translate")]:
            del el.attrib[attr]
    img = card.find(".//img")
    img.set("src", IMAGE)
    img.set("alt", NAME_EN)
    img.set("loading", "lazy")
    card.find(".//span").text = NAME_EN
    key = lambda c: (c.get("href"), "".join(c.itertext()).strip())
    for previous, current in reversed(list(zip(row[:-1], row[1:]))):
        if key(previous) == key(current):
            row.remove(current)
    row.append(card)
    view.arch_db = etree.tostring(tree, encoding="unicode")
    view.flush_recordset()
    # A translation term can include markup (<span>Lifestyle</span>): look it up.
    terms, _context = view.get_field_translations("arch_db", ["ar_001"])
    view.update_field_translations("arch_db", {"ar_001": {
        t["source"]: (t["value"] or t["source"]).replace(NAME_EN, NAME_AR)
        for t in terms if NAME_EN in t["source"]
    }})
    for lang in ("en_US", "ar_001"):
        tree = etree.fromstring(view.with_context(lang=lang).arch_db)
        print(view.id, lang, ["".join(c.itertext()).strip() for c in tree.xpath("//a[contains(@class, 'afk_cat')]")])
env.cr.commit()
