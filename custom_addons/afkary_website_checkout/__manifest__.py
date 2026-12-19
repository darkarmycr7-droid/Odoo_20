{
    "name": "Afkary Website Checkout",
    "version": "20.0.1.0.0",
    "summary": "Kuwait address form: Area dropdown and local labels",
    "description": """
Odoo's address form uses generic labels (City, Street and Number, Apartment...)
that don't match Kuwaiti addresses. This module renames them, in English and
Arabic: Governorate, Area, Block / Street / Avenue, House / Building / Floor /
Apartment, with example placeholders. It also turns on the Area dropdown for Kuwait: Odoo 20 offers it only for a
fixed list of countries. The areas are the Kuwait cities (Contacts >
Configuration > Cities), used when "Enforce Cities" is ticked on Kuwait.
""",
    "category": "Website/Website",
    "author": "Afkary",
    "license": "LGPL-3",
    # website_sale (not only portal): the view is then created with the website fields loaded
    "depends": ["portal", "website_sale", "base_address_extended"],
    "data": ["views/address_templates.xml"],
    "installable": True,
}
