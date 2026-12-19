"""Put the Afkary Expo logo and name on the website and the company.

python odoo/odoo-bin shell -c odoo.conf -d DBNAME --no-http < scripts/afkary_branding.py

Website: wide logo, name beside the calligraphy (header + footer), browser tab icon, site name, page texts (EN + AR).
Company: name and original logo (invoices, quotations, receipts, emails). Safe to run again.
"""
import json
import re

from odoo.tools.binary import BinaryBytes
from odoo.tools.misc import file_path

NAME = "Afkary Expo"
website = env["website"].browse(1)
company = website.company_id
assert company.name in ("Afkary", NAME), company.name


def image(name):
    with open(file_path(f"afkary_website_home/static/img/{name}"), "rb") as fh:
        return BinaryBytes(fh.read())


logo = image("afkary_expo_logo.png")
website.write({"name": NAME, "logo": image("afkary_expo_logo_wide.png"), "favicon": image("afkary_expo_icon.png")})
company.write({"name": NAME, "logo": logo})



def rename(text):
    text = re.sub(r"\bAfkary\b(?! Expo)", NAME, text)
    text = re.sub(r"(?<!معرض )(?<!معارض )(?<!ل)أفكاري", "معرض أفكاري", text)
    # "معرض" is masculine
    text = text.replace("معرض أفكاري وما يميّزها", "معرض أفكاري وما يميّزه")
    return text.replace("كيف تستخدم معرض أفكاري بياناتك الشخصية وتحميها",
                        "كيف يستخدم معرض أفكاري بياناتك الشخصية ويحميها")


# Page texts, browser tab titles and search descriptions. Each language is stored as a full copy of the page: edit them one by
# one so that English and Arabic stay paired.
KEYS = ["website.homepage", "website.about-us", "website.delivery", "website.contactus",
        "website.returns", "website.faq", "website.stores", "website.privacy_policy",
        "website.template_footer_links", "website.footer_copyright_company_name"]
views = env["ir.ui.view"].search([("website_id", "=", website.id), ("key", "in", KEYS)])
for field in ("arch_db", "website_meta_title", "website_meta_description"):
    env.cr.execute(f"SELECT id, {field} FROM ir_ui_view WHERE id = ANY(%s)", [views.ids])
    for view_id, before in env.cr.fetchall():
        after = {lang: rename(text) for lang, text in (before or {}).items() if text}
        if before and after != before:
            env.cr.execute(f"UPDATE ir_ui_view SET {field} = %s::jsonb WHERE id = %s",
                           [json.dumps(after), view_id])
            print("updated:", field, views.browse(view_id).key)
env.invalidate_all()
for view in views:
    view.write({"priority": view.priority})  # drops the cached templates
env.cr.commit()
print("website:", website.name, "| company:", company.name)
