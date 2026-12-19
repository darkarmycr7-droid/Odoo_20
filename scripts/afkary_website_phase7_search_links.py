"""Afkary website, Phase 7: seasonal links in the search box's "Popular searches".

Run inside an Odoo shell (after Phase 2 and updating afkary_smart_search):
    cd ~/odoo20 && source venv/bin/activate
    python odoo/odoo-bin shell -c odoo.conf -d <DB> --no-http < scripts/afkary_website_phase7_search_links.py

Each link opens a Phase 2 category during its season only (calendar: section 11
of docs/afkary-website-redesign.md) and stays hidden while the category has no
published products. Safe to run again: existing links are left as staff edited
them. Afterwards, manage them in Website > Configuration > Search > Popular Searches.

Ramadan, Girgian and Eid follow the moon: their 2027 dates below are estimates
and need new dates every year.
"""
AR = "ar_001"
MODULE = "__afkary__"
Popular = env["afkary.search.popular"]

# xmlid, label EN, label AR, category, from, until, every year
LINKS = [
    ("popular_ramadan", "Ramadan & Eid", "رمضان والعيد", "cat_ramadan", "2027-01-18", "2027-03-12", False),
    ("popular_girgian", "Girgian", "القرقيعان", "cat_girgian", "2027-02-11", "2027-02-23", False),
    ("popular_eid_adha", "Eid al-Adha", "عيد الأضحى", "cat_ramadan", "2027-05-02", "2027-05-19", False),
    ("popular_national_day", "National Day", "العيد الوطني", "cat_national_day", "2027-02-15", "2027-02-26", True),
    ("popular_winter", "Winter", "الشتاء", "cat_winter", "2026-11-01", "2027-02-28", True),
    ("popular_summer", "Summer", "الصيف", "cat_summer", "2027-06-01", "2027-08-31", True),
    ("popular_back_school", "Back to School", "العودة إلى المدارس", "cat_back_school", "2027-08-01", "2027-09-30", True),
    ("popular_seasonal", "Seasonal", "المواسم", "cat_seasonal", False, False, False),
]

for index, (xmlid, label, label_ar, category, date_from, date_to, yearly) in enumerate(LINKS):
    if env.ref(f"{MODULE}.{xmlid}", raise_if_not_found=False):
        print(f"[phase7] {label}: already there, left unchanged")
        continue
    link = Popular.with_context(lang="en_US").create({
        "name": label,
        "sequence": 30 + index,
        "category_id": env.ref(f"{MODULE}.{category}").id,
        "date_from": date_from,
        "date_to": date_to,
        "repeat_yearly": yearly,
    })
    link.with_context(lang=AR).name = label_ar
    env["ir.model.data"].create({
        "module": MODULE, "name": xmlid, "model": Popular._name, "res_id": link.id, "noupdate": True,
    })
    print(f"[phase7] {label}: created")

env.cr.commit()
