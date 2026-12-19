"""Everyday English and Arabic words for colours, materials and sizes.

They only let "grey" meet "Gray" or "رمادي": the values themselves always come
from the attributes and texts of the products. Arabic words are written the way
``normalize_text`` returns them (bare alef, ه for ة, ي for ى).
"""

from .text import stem, tokenize

COLORS = {
    "black": ("black", "اسود", "سوداء", "سودا"),
    "white": ("white", "ابيض", "بيضاء", "بيضا"),
    "grey": ("grey", "gray", "رمادي", "رصاصي"),
    "charcoal": ("charcoal", "فحمي"),
    "red": ("red", "احمر", "حمراء", "حمرا"),
    "blue": ("blue", "ازرق", "زرقاء", "زرقا"),
    "navy": ("navy", "كحلي"),
    "turquoise": ("turquoise", "teal", "تركواز"),
    "green": ("green", "اخضر", "خضراء", "خضرا"),
    "olive": ("olive", "زيتي", "زيتوني"),
    "yellow": ("yellow", "اصفر", "صفراء", "صفرا"),
    "orange": ("orange", "برتقالي"),
    "brown": ("brown", "بني"),
    "beige": ("beige", "بيج"),
    "sand": ("sand", "رملي"),
    "ivory": ("ivory", "عاجي"),
    "cream": ("cream", "كريمي"),
    "pink": ("pink", "وردي", "زهري"),
    "purple": ("purple", "violet", "lilac", "بنفسجي"),
    "gold": ("gold", "golden", "ذهبي"),
    "silver": ("silver", "فضي"),
    "clear": ("clear", "transparent", "شفاف"),
    "natural": ("natural", "طبيعي"),
}
# Close shades: offered as alternatives, never presented as the colour asked for.
NEAR_COLORS = {
    "black": ("charcoal",), "grey": ("charcoal", "silver"), "charcoal": ("black", "grey"),
    "white": ("ivory", "cream"), "ivory": ("cream", "white", "beige"), "cream": ("ivory", "beige"),
    "beige": ("sand", "cream", "natural", "ivory"), "sand": ("beige", "natural"),
    "natural": ("beige", "sand"), "green": ("olive",), "olive": ("green",),
    "blue": ("navy", "turquoise"), "navy": ("blue",), "turquoise": ("blue", "green"),
    "brown": ("natural",), "yellow": ("gold",), "gold": ("yellow",), "red": ("pink",),
    "pink": ("red",), "silver": ("grey",),
}
MATERIALS = {
    "wood": ("wood", "wooden", "خشب", "خشبي", "خشبيه"),
    "glass": ("glass", "زجاج", "زجاجي", "زجاجيه"),
    "ceramic": ("ceramic", "porcelain", "سيراميك", "خزف"),
    "stoneware": ("stoneware", "فخار"),
    "cotton": ("cotton", "قطن", "قطني", "قطنيه"),
    "linen": ("linen", "كتان", "كتاني"),
    "bamboo": ("bamboo", "خيزران", "بامبو"),
    "metal": ("metal", "معدن", "معدني", "معدنيه"),
    "steel": ("steel", "فولاذ", "ستيل"),
    "aluminium": ("aluminium", "aluminum", "المونيوم"),
    "leather": ("leather", "جلد", "جلدي"),
    "velvet": ("velvet", "مخمل", "مخملي"),
    "plastic": ("plastic", "بلاستيك", "بلاستيكي"),
}
SIZES = {
    "small": ("small", "صغير", "صغيره"),
    "medium": ("medium", "وسط", "متوسط", "متوسطه"),
    "large": ("large", "big", "كبير", "كبيره"),
    "xs": ("xs",), "s": (), "xl": ("xl",), "2xl": ("xxl",), "3xl": ("xxxl",),
}
LEXICONS = {"color": COLORS, "material": MATERIALS, "size": SIZES}

# How the role of an attribute is recognised from its name, in any language.
ROLE_WORDS = {
    "color": {"color", "colour", "لون"},
    "size": {"size", "مقاس", "حجم"},
    "material": {"material", "fabric", "ماده", "خامه", "قماش"},
    "brand": {"brand", "manufacturer", "علامه", "ماركه"},
}

_INDEX = {
    role: {stem(word): key for key, words in lexicon.items() for word in words}
    for role, lexicon in LEXICONS.items()
}


def canonical(role, value):
    """Keys designated by a text: canonical("color", "Clear glass") -> {"clear"}.

    Words outside the lexicon stand for themselves, so any attribute value works.
    """
    tokens = [stem(token) for token in tokenize(value)]
    index = _INDEX.get(role, {})
    keys = {index[token] for token in tokens if token in index}
    return keys or ({" ".join(tokens)} if tokens else set())


def lexicon_key(role, token):
    return _INDEX.get(role, {}).get(stem(token))


def attribute_role(names):
    tokens = {token.removeprefix("ال") for name in names for token in tokenize(name)}
    return next((role for role, words in ROLE_WORDS.items() if tokens & words), None)
