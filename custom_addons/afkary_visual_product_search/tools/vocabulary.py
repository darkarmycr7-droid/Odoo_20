"""What the image model can recognise in a photo, with English and Arabic names.

Each entry is ``key: (English name used in the prompt, English label, Arabic label)``.
The English name is what the model compares the photo with ("a photo of a
desk lamp."); the labels are what customers and reports see. The model is
never told about products: products are compared with these words through their
own images, names and categories.

Changing these lists changes the labels' fingerprint, and the labels are then
computed again by the next indexing run.
"""

# Kinds of objects. "negative" ones are not products (people, animals,
# landscapes...): a photo of them is answered with "no suitable product".
TYPES = {
    # Furniture
    "office_chair": ("office chair", "Office chair", "كرسي مكتب"),
    "chair": ("chair", "Chair", "كرسي"),
    "armchair": ("armchair", "Armchair", "كرسي بذراعين"),
    "stool": ("stool", "Stool", "مقعد صغير"),
    "sofa": ("sofa", "Sofa", "كنبة"),
    "bed": ("bed", "Bed", "سرير"),
    "desk": ("desk", "Desk", "مكتب"),
    "table": ("table", "Table", "طاولة"),
    "cabinet": ("cabinet", "Cabinet", "خزانة"),
    "wardrobe": ("wardrobe", "Wardrobe", "دولاب ملابس"),
    "drawers": ("chest of drawers", "Chest of drawers", "خزانة أدراج"),
    "shelf": ("bookshelf", "Shelf", "رف"),
    "partition": ("acoustic partition screen", "Partition screen", "حاجز فاصل"),
    "floor_mat": ("chair floor mat", "Floor mat", "حصيرة أرضية"),
    # Storage and organisation
    "storage_box": ("storage box", "Storage box", "صندوق تخزين"),
    "trash_bin": ("trash bin", "Bin", "سلة مهملات"),
    "laundry_basket": ("laundry basket", "Laundry basket", "سلة غسيل"),
    "basket": ("woven basket", "Basket", "سلة"),
    "desk_organizer": ("desk organizer", "Desk organiser", "منظم مكتب"),
    "drawer_organizer": ("drawer organizer", "Drawer organiser", "منظم أدراج"),
    "cable_box": ("cable management box", "Cable box", "صندوق أسلاك"),
    # Lighting
    "desk_lamp": ("desk lamp", "Desk lamp", "مصباح مكتب"),
    "floor_lamp": ("floor lamp", "Floor lamp", "مصباح أرضي"),
    "ceiling_lamp": ("ceiling lamp", "Ceiling lamp", "مصباح سقف"),
    "chandelier": ("chandelier", "Chandelier", "ثريا"),
    "lantern": ("lantern", "Lantern", "فانوس"),
    # Decor
    "vase": ("vase", "Vase", "مزهرية"),
    "dried_flowers": ("bunch of dried flowers", "Dried flowers", "زهور مجففة"),
    "candle": ("candle", "Candle", "شمعة"),
    "diffuser": ("reed diffuser", "Diffuser", "معطر بأعواد"),
    "cushion": ("cushion", "Cushion", "وسادة"),
    "throw": ("blanket", "Blanket", "بطانية"),
    "rug": ("rug", "Rug", "سجادة"),
    "mirror": ("mirror", "Mirror", "مرآة"),
    "frame": ("picture frame", "Picture frame", "إطار صور"),
    "wall_art": ("wall art", "Wall art", "لوحة جدارية"),
    "clock": ("wall clock", "Clock", "ساعة حائط"),
    "plant": ("potted plant", "Plant", "نبتة"),
    # Kitchen and dining
    "tray": ("serving tray", "Serving tray", "صينية تقديم"),
    "plate": ("plate", "Plate", "صحن"),
    "bowl": ("bowl", "Bowl", "وعاء"),
    "mug": ("mug", "Mug", "كوب"),
    "cup": ("cup", "Cup", "فنجان"),
    "drinking_glass": ("drinking glass", "Glass", "كأس"),
    "jar": ("storage jar", "Jar", "برطمان"),
    "teapot": ("teapot", "Teapot", "إبريق شاي"),
    "dallah": ("arabic coffee pot", "Coffee pot (dallah)", "دلة"),
    "kettle": ("kettle", "Kettle", "غلاية"),
    "cutlery": ("cutlery", "Cutlery", "أدوات مائدة"),
    "cookware": ("cooking pot", "Cookware", "أواني طبخ"),
    "lunchbox": ("lunchbox", "Lunchbox", "صندوق طعام"),
    "bottle": ("water bottle", "Bottle", "قارورة"),
    # Bathroom and textiles
    "towel": ("towel", "Towel", "منشفة"),
    "soap_dispenser": ("soap dispenser", "Soap dispenser", "موزع صابون"),
    "bedding": ("bed sheets", "Bedding", "مفارش سرير"),
    # Gifts and toys
    "gift_box": ("gift box", "Gift box", "علبة هدايا"),
    "gift_bag": ("gift bag", "Gift bag", "كيس هدايا"),
    "wooden_toy": ("wooden toy", "Wooden toy", "لعبة خشبية"),
    "soft_toy": ("stuffed toy", "Soft toy", "دمية محشوة"),
    "toy": ("toy", "Toy", "لعبة"),
    "board_game": ("board game", "Board game", "لعبة لوحية"),
    # Office and electronics
    "monitor": ("computer monitor", "Monitor", "شاشة"),
    "laptop": ("laptop", "Laptop", "حاسوب محمول"),
    "phone": ("smartphone", "Phone", "هاتف"),
    "keyboard": ("computer keyboard", "Keyboard", "لوحة مفاتيح"),
    "headphones": ("headphones", "Headphones", "سماعات"),
    "software_box": ("software box", "Software", "برنامج"),
    "cable": ("cable", "Cable", "كابل"),
    # Stationery
    "notebook": ("notebook", "Notebook", "دفتر"),
    "book": ("book", "Book", "كتاب"),
    "pen": ("pen", "Pen", "قلم"),
    "pencil": ("pencil", "Pencil", "قلم رصاص"),
    "marker": ("marker pen", "Marker", "قلم تحديد"),
    "highlighter": ("highlighter", "Highlighter", "قلم تظليل"),
    "scissors": ("scissors", "Scissors", "مقص"),
    "stapler": ("stapler", "Stapler", "دباسة"),
    "folder": ("file folder", "Folder", "ملف"),
    # Fashion and personal care
    "backpack": ("backpack", "Backpack", "حقيبة ظهر"),
    "handbag": ("handbag", "Handbag", "حقيبة يد"),
    "shoe": ("shoe", "Shoes", "حذاء"),
    "clothing": ("shirt", "Clothing", "ملابس"),
    "watch": ("wristwatch", "Watch", "ساعة يد"),
    "glasses": ("eyeglasses", "Glasses", "نظارة"),
    "perfume": ("perfume bottle", "Perfume", "عطر"),
    "cosmetics": ("cosmetics", "Cosmetics", "مستحضرات تجميل"),
    # Not products
    "person": ("person", "Person", "شخص"),
    "baby": ("baby", "Baby", "طفل رضيع"),
    "cat": ("cat", "Cat", "قطة"),
    "dog": ("dog", "Dog", "كلب"),
    "bird": ("bird", "Bird", "طائر"),
    "car": ("car", "Car", "سيارة"),
    "bicycle": ("bicycle", "Bicycle", "دراجة"),
    "building": ("building", "Building", "مبنى"),
    "landscape": ("landscape", "Landscape", "منظر طبيعي"),
    "screenshot": ("screenshot", "Screenshot", "لقطة شاشة"),
    "document": ("text document", "Document", "مستند"),
    "painting": ("painting", "Painting", "لوحة فنية"),
    "food": ("food", "Food", "طعام"),
    "fruit": ("fruit", "Fruit", "فاكهة"),
}
NEGATIVE_TYPES = frozenset({
    "person", "baby", "cat", "dog", "bird", "car", "bicycle", "building", "landscape", "screenshot", "document",
    "painting", "food", "fruit",
})

# Same keys as the colours of the AI product finder's lexicon, so that a colour
# seen in a photo meets the colour values of the products.
COLORS = {
    "black": ("black", "Black", "أسود"),
    "white": ("white", "White", "أبيض"),
    "grey": ("grey", "Grey", "رمادي"),
    "red": ("red", "Red", "أحمر"),
    "blue": ("blue", "Blue", "أزرق"),
    "navy": ("navy blue", "Navy", "كحلي"),
    "turquoise": ("turquoise", "Turquoise", "تركواز"),
    "green": ("green", "Green", "أخضر"),
    "olive": ("olive green", "Olive", "زيتي"),
    "yellow": ("yellow", "Yellow", "أصفر"),
    "orange": ("orange", "Orange", "برتقالي"),
    "brown": ("brown", "Brown", "بني"),
    "beige": ("beige", "Beige", "بيج"),
    "cream": ("cream", "Cream", "كريمي"),
    "pink": ("pink", "Pink", "وردي"),
    "purple": ("purple", "Purple", "بنفسجي"),
    "gold": ("gold", "Gold", "ذهبي"),
    "silver": ("silver", "Silver", "فضي"),
    "clear": ("transparent", "Clear", "شفاف"),
    "natural": ("natural wood", "Natural", "طبيعي"),
}

COLOR_HEX = {
    "black": "#1f1f1f", "white": "#ffffff", "grey": "#9a9a9a", "red": "#c0392b", "blue": "#2e6fd8",
    "navy": "#1f2f5c", "turquoise": "#2bb3b1", "green": "#3c9a4d", "olive": "#77783a", "yellow": "#f2c94c",
    "orange": "#ec8a2f", "brown": "#7b5237", "beige": "#dccbab", "cream": "#f3ead4", "pink": "#ec9fbd",
    "purple": "#8559b3", "gold": "#c9a245", "silver": "#c9ced4", "clear": "#eef6fa", "natural": "#c8a27a",
}

# Colours measured on pixels, with the shades each one covers. "Clear" and
# "silver" cannot be told from white or grey by pixels alone.
PALETTE = {
    "black": ("#1f1f1f", "#2e2e2e"), "white": ("#ffffff", "#f1f1ef"), "grey": ("#9a9a9a", "#6b6b6b", "#c4c4c4"),
    "red": ("#c0392b", "#8e2a22"), "blue": ("#2e6fd8", "#5b8fd6", "#24508f"), "navy": ("#1f2f5c",),
    "turquoise": ("#2bb3b1", "#1e6f7a", "#18555e"), "green": ("#3c9a4d", "#2f5d3a", "#7fa67a"),
    "olive": ("#77783a",), "yellow": ("#f2c94c", "#d9a520"), "orange": ("#ec8a2f", "#c8652a"),
    "brown": ("#7b5237", "#5a3b28"), "beige": ("#dccbab", "#e6dccb"), "cream": ("#f3ead4",),
    "pink": ("#ec9fbd", "#d77b93"), "purple": ("#8559b3", "#5e3c86"), "gold": ("#c9a245",),
    "natural": ("#c8a27a", "#b98a58", "#d4b48c"),
}

MATERIALS = {
    "wood": ("wood", "Wood", "خشب"),
    "glass": ("glass", "Glass", "زجاج"),
    "ceramic": ("ceramic", "Ceramic", "سيراميك"),
    "stoneware": ("stoneware", "Stoneware", "فخار"),
    "metal": ("metal", "Metal", "معدن"),
    "brass": ("brass", "Brass", "نحاس"),
    "plastic": ("plastic", "Plastic", "بلاستيك"),
    "fabric": ("fabric", "Fabric", "قماش"),
    "leather": ("leather", "Leather", "جلد"),
    "wicker": ("wicker", "Wicker", "خوص"),
    "bamboo": ("bamboo", "Bamboo", "خيزران"),
    "paper": ("paper", "Paper", "ورق"),
    "marble": ("marble", "Marble", "رخام"),
}

# Shape and design, shown as visual characteristics only.
STYLES = {
    "round": ("round", "Round", "دائري"),
    "square": ("square", "Square", "مربع"),
    "rectangular": ("rectangular", "Rectangular", "مستطيل"),
    "tall": ("tall and slim", "Tall and slim", "طويل ونحيف"),
    "curved": ("curved", "Curved", "منحني"),
    "spiral": ("spiral bound", "Spiral bound", "سلكي"),
    "striped": ("striped", "Striped", "مخطط"),
    "ribbed": ("ribbed", "Ribbed", "مضلع"),
    "patterned": ("patterned", "Patterned", "منقوش"),
    "floral": ("floral pattern", "Floral", "مزهر"),
    "woven": ("woven", "Woven", "منسوج"),
    "minimalist": ("minimalist", "Minimalist", "بسيط"),
    "modern": ("modern", "Modern", "عصري"),
    "vintage": ("vintage", "Vintage", "كلاسيكي"),
    "rustic": ("rustic", "Rustic", "ريفي"),
    "glossy": ("glossy", "Glossy", "لامع"),
    "matte": ("matte", "Matte", "مطفي"),
}

PROMPTS = {
    "type": ("a photo of a {}.", "a product photo of a {}."),
    "color": ("a photo of a {} object.", "a {} colored product."),
    "material": ("a photo of an object made of {}.", "a {} product."),
    "style": ("a photo of a {} object.", "a {} design."),
    "category": ("a photo of {}.", "a product photo from the {} section of a shop."),
    "name": ("a photo of a {}.",),
}

# What the model compares photos with. Colours are measured on the pixels instead
# (``images.dominant_colors``): the model tends to name the colour of the scene.
VOCABULARIES = {"type": TYPES, "material": MATERIALS, "style": STYLES}
LABELS = {**VOCABULARIES, "color": COLORS}


def label(kind, key, lang):
    """Name of a recognised value in the customer's language ('' when unknown)."""
    entry = LABELS.get(kind, {}).get(key)
    if not entry:
        return ""
    return entry[2] if (lang or "").startswith("ar") else entry[1]


def fingerprint():
    import hashlib
    import json
    data = json.dumps([VOCABULARIES, PROMPTS], sort_keys=True)
    return hashlib.sha1(data.encode()).hexdigest()[:12]
