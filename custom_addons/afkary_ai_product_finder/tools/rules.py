"""Request parser used when no AI provider is available (English and Arabic).

It understands budgets, colours, materials, sizes, quantities, packs, several
products at once, and follow-up questions. Whatever is left is the product.
"""

import copy
import re

from odoo.addons.afkary_smart_search.tools import normalize_text

from .intent import new_intent, new_item
from .lexicon import canonical, lexicon_key
from .text import stem, tokenize, word_matches

_FILS = r"(?:fils|فلس)"
_DINAR = r"(?:kwd|k\.?d\b\.?|dinars?|دينار(?:ا|ات)?|د\.?\s?ك\b\.?)"
_UNIT = rf"\s*({_FILS}|{_DINAR})?"
_AMOUNT = r"(\d+(?:\.\d+)?)"
_MAX = (
    r"(?:(?:not|no) (?:more|over|above|higher|greater)(?: than)?|(?:مو|مش|ليس) (?:اكثر|اعلي) من|ما يزيد عن"
    r"|(?<!not )(?<!no )(?:under|below|less than|lower than|cheaper than)|up to|at most|max(?:imum)?|within|no more than|not more than"
    r"|budget (?:of|is)|(?<!مو )(?<!مش )(?<!ليس )اقل من|تحت|ارخص من|حد اقصي|بحدود|في حدود|لا يزيد عن|لا يتجاوز|ميزانيه)"
)
_MIN = (
    r"(?:over|above|(?:more|higher|greater) than|(?:not|no) (?:less|lower|under|below)(?: than)?|at least"
    r"|min(?:imum)?(?: of)?|(?:starting )?from|starting at|(?:مو|مش|ليس) اقل من|حد ادني|اكثر من|اعلي من|فوق|ابتداء من|لا يقل عن)"
)

_BETWEEN = re.compile(
    rf"(?:between|from|بين|من)?\s*{_AMOUNT}{_UNIT}\s*(?:and|to|-|–|الي|و)\s*{_AMOUNT}\s*({_FILS}|{_DINAR})")
_BETWEEN_WORD = re.compile(rf"(?:between|بين)\s*{_AMOUNT}{_UNIT}\s*(?:and|to|-|–|و|الي)\s*{_AMOUNT}{_UNIT}")
_PRICE_MAX = re.compile(rf"{_MAX}\s*{_AMOUNT}{_UNIT}")
_PRICE_MIN = re.compile(rf"{_MIN}\s*{_AMOUNT}{_UNIT}")
# "5 KD or more": the currency is needed, "5 or more chairs" is a quantity.
_OR_LESS = re.compile(rf"{_AMOUNT}\s*({_FILS}|{_DINAR})\s*(?:(?:or|and|&) (?:less|below|under|lower)\b|(?:او|و)\s*اقل)")
_OR_MORE = re.compile(
    rf"{_AMOUNT}\s*({_FILS}|{_DINAR})\s*(?:(?:or|and|&) (?:more|above|over|up|higher|upwards?)\b|(?:او|و)\s*(?:اكثر|اعلي|فوق))")
_PRICE_ONLY = re.compile(rf"(?:for|ب)?\s*{_AMOUNT}\s*({_FILS}|{_DINAR})")

_PACK = re.compile(
    r"(?:in )?(?:packs?|sets?|box(?:es)?|طقم|باك|عبوه) (?:of|من)?\s*(\d+)|(\d+)\s*-?(?:pack|pcs?|pieces?|قطع|قطعه)\b")
_BROAD = re.compile(
    r"\b(?:supplies|products|items|stuff|things|essentials|accessories|collection|range|decor)\b"
    r"|(?<!\w)(?:ادوات|لوازم|مستلزمات|منتجات|اغراض)(?!\w)")
_PEOPLE = re.compile(
    r"(?:for|ل)\s*(\d+)\s+(?:employees?|people|persons?|guests?|kids|children|students?|staff"
    r"|موظف\w*|اشخاص|شخص\w*|ضيوف|ضيف\w*|اطفال|طفل\w*|طلاب|طالب\w*)")
_DIMENSION = re.compile(r"\d+(?:\.\d+)?\s*(?:x|×|\*)\s*\d+(?:\.\d+)?(?:\s*cm)?|\d+(?:\.\d+)?\s*(?:cm|mm|سم|ml|kg|g)\b")
_USE = re.compile(r"\bfor (?:my |the |our |a |an )?([^\W\d_]+)(?: room)?\b|\bلل([^\W\d_]{3,})\b")

# How people start: taken out first, or "looking for a drawer" reads like "for school".
_OPENING = re.compile(
    r"\b(?:(?:look(?:ing)?|search(?:ing)?|hunting|shopping|ask(?:ing)?|browsing) (?:for|at)"
    r"|(?:in|on) (?:the )?(?:market|search|need|hunt) (?:for|of)|(?:i'?m|im|i am|we'?re|we are) after"
    r"|(?:interested|interest) in|thinking (?:of|about)|do you (?:guys )?(?:have|sell|carry|stock|got)"
    r"|is there|are there|have you got|where (?:can i (?:find|get|buy)|are|is)|can i (?:get|have|buy|see|find)"
    r"|(?:i|we) (?:would|'?d) (?:like|love)(?: to (?:buy|get|have|see|order|purchase|find))?"
    r"|(?:want|need|like|love|have|trying|hoping) to (?:buy|get|have|see|order|purchase|find))\b"
    r"|(?<!\w)(?:ا?دور (?:علي|عن)|ابحث عن|هل (?:يوجد|لديكم|عندكم|يتوفر)|(?:في|فيه) عندكم|وين (?:القي|احصل)|(?:اريد|ابي|ابغي|احتاج) (?:شراء|اشتري))(?!\w)")

_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "dozen": 12, "واحد": 1, "واحده": 1, "اثنين": 2, "ثنتين": 2, "حبتين": 2,
    "ثلاث": 3, "ثلاثه": 3, "اربع": 4, "اربعه": 4, "خمس": 5, "خمسه": 5, "عشر": 10, "عشره": 10,
}
_ORDINALS = {
    "first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4,
    "fifth": 5, "sixth": 6, "الاول": 1, "الاولي": 1, "الثاني": 2, "الثانيه": 2, "الثالث": 3,
    "الثالثه": 3, "الرابع": 4, "الرابعه": 4,
}
_ORDINAL = re.compile(r"(?<!\w)[ولب]?(" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + r")(?!\w)")
_POSITION = re.compile(r"(?:#|\b(?:number|no|option|product|item)\.? |(?<!\w)[ولب]?رقم )(\d+)")
_FIRST_N = re.compile(r"\bfirst (two|three|2|3)\b|\b(?:these|those|the|both) (two|three|2|3)\b|\bboth\b|اول (?:اثنين|منتجين)|هذين|الاثنين")
_IT = re.compile(r"\b(?:it|this|that|this one|that one|them)\b|(?<!\w)(?:هذا|هذه|هذي|هاذا)(?!\w)")

_ADD = re.compile(r"\b(?:add|put)\b|(?<!\w)(?:اضف|ضيف|حط|اضافه)(?!\w)")
_CART = re.compile(r"(?:to|in|into) (?:my |the )?(?:shopping )?(?:cart|bag|basket)|(?:الي|في|علي|ل)\s?(?:ال)?(?:سله|سلتي|عربه)(?: التسوق)?|للسله")
_COMPARE = re.compile(r"\b(?:compare|comparison|versus|vs|difference between)\b|قارن|مقارنه|الفرق بين")
_SIMILAR = re.compile(r"\b(?:similar|alternatives?|like (?:this|it|that|the))\b|مشابه\w*|يشبه|مثل هذ\w|بديل|بدائل")
_RELATED = re.compile(r"\b(?:accessor(?:y|ies)|goes? with|go well with|bought together|related)\b|ملحقات|اكسسوارات ل|يناسبه|يشتري\w* معه?")
_MORE = re.compile(r"^(?:show (?:me )?)?more(?: results| products| options)?$|^(?:اعرض |عرض )?(?:ال)?مزيد$")
_CHAT = re.compile(r"^(?:hi|hello|hey|thanks?|thank you|ok|okay|help|good (?:morning|evening)|who are you|what can you do|مرحبا|اهلا|هلا|السلام عليكم|شكرا|مساعده|من انت)\b[\s,!]*")

_SORTS = [
    ("best_selling", re.compile(r"\b(?:best[- ]?sell(?:ing|ers?)|top[- ]?sell(?:ing|ers?)|most popular|popular|trending)\b|(?:ال)?اكثر مبيعا|الاكثر شعبيه")),
    ("newest", re.compile(r"\b(?:newest|latest|new arrivals|just arrived)\b|وصل حديثا|(?:ال)?احدث")),
    ("rating", re.compile(r"\b(?:best|top|highest)[- ]rated\b|(?:ال)?اعلي تقييما")),
    ("price_asc", re.compile(r"\b(?:cheap(?:est)?|lowest[- ]pric\w+|least expensive|most affordable)\b|(?:ال)?ارخص|الاقل سعرا")),
    ("price_desc", re.compile(r"\b(?:most expensive|priciest|highest[- ]pric\w+)\b|(?:ال)?اغلي|الاعلي سعرا")),
]
_PICKS = {"price_asc": "cheapest", "price_desc": "most_expensive", "best_selling": "best_selling", "rating": "best_rated"}
_IN_STOCK = re.compile(r"\b(?:in[- ]stock|(?:currently |now )?available(?: now)?)\b|(?:ال)?متوفر\w*|(?:ال)?متاح\w*")
_ON_SALE = re.compile(r"\b(?:on (?:sale|offer)|discount(?:ed|s)?|offers?|deals?)\b|(?:ال)?(?:عروض|تخفيضات|خصومات|خصم|مخفض\w*)")
_ONLY = re.compile(r"\b(?:only|just)\b|(?<!\w)(?:فقط|بس)(?!\w)")
_ONES = re.compile(r"\b(?:ones?|those|these|them)\b|(?<!\w)منها(?!\w)")
# Words that open a new request rather than narrow the previous one.
_NEW = re.compile(
    r"\b(?:something|anything|find|products|looking for|i need|i want)\b"
    r"|(?<!\w)(?:شي|شيء|(?:ال)?منتجات|ابحث عن|اريد|احتاج|ابي|ابغي)(?!\w)")
_CHEAPER = re.compile(r"^(?:(?:something|anything|show me|any) )*cheaper(?: ones?| options?)?$|^ارخص$")
_SPLIT = re.compile(r"[,;&+]|\band\b|\bplus\b|(?<!\w)و(?=\s*\d)|(?<!\w)و\s")

_STOP = set(
    "help helping assist expensive pricey budget am im ive id ill re ve d t isnt dont cant were been being they he she him her his them their someone"
    " really very quite maybe perhaps actually basically hey hi hello thanks thank ok yes yeah sir madam"
    " possible possibly currently today quickly urgently great cool beautiful pretty lovely cute cheap affordable"
    " purchase order shop store available new where when why got must should may might try trying"
    " recommendation recommendations suggestion suggestions idea ideas choose choice anyone everyone"
    " a an the i me my we our us you your it its is are was be do does did have has can could would will"
    " please need needs want wants looking look find search show give get buy some any all of for from to"
    " in on at with by and or that this these those which what who one ones only just also too so then"
    " something anything product products item items thing things stuff supplies supply options option"
    " recommend suggest like let there here if s m ll kind type good nice best see tell about comes come"
    " how much price priced cost costs currently now colour color size material made each piece pieces"
    " brand cheaper results previous new ones using use used not no more less than "
    " لامي لابي لابني لابنتي لزوجتي لزوجي لاختي لاخي لصديقي لصديقتي ساعدني ساعدوني غالي غاليه حلو حلوه جميل جميله ممكن ابحث ادور لدي لديكم عندي شراء اشتري شو ايش وش محتاج محتاجه نبي ودي"
    " انا اريد اريده ابي ابغي ابغا احتاج نحتاج ابحث عن اعرض لي ورني وريني اعطني هل من في علي الي مع او و"
    " ما هو هي هذا هذه هذي منتج منتجات اغراض شي شيء اشياء بعض كل كم سعر بسعر لون بلون مقاس فقط بس لو سمحت"
    " ايهم ايهما ايها ارني يوجد عندكم ايجاد ال ل ب الذي التي ادوات لوازم قطعه حبه".split()
)


def _is_stop(token):
    return token in _STOP or token.removeprefix("ال") in _STOP


def _amount(value, unit):
    amount = float(value)
    return amount / 1000 if unit and re.fullmatch(_FILS, unit) else amount


class _Text:
    """The message being consumed: whatever a rule recognises is taken out."""

    def __init__(self, text):
        self.text = text

    def take(self, pattern):
        match = pattern.search(self.text)
        if match:
            self.text = f"{self.text[:match.start()]} , {self.text[match.end():]}"
            self.text = re.sub(r"^[\s,]+|[\s,]+$", "", self.text)
        return match

    def drop(self, pattern):
        """Like take, without leaving a separator behind."""
        match = pattern.search(self.text)
        if match:
            self.text = f"{self.text[:match.start()]} {self.text[match.end():]}".strip()
        return match


def _parse_prices(text, result):
    if match := text.drop(_BETWEEN_WORD) or text.drop(_BETWEEN):
        low, low_unit, high, high_unit = match.groups()
        result["price_min"] = _amount(low, low_unit or high_unit)
        result["price_max"] = _amount(high, high_unit)
        return
    if match := text.drop(_OR_LESS) or text.drop(_PRICE_MAX):
        result["price_max"] = _amount(*match.groups())
    if match := text.drop(_OR_MORE) or text.drop(_PRICE_MIN):
        result["price_min"] = _amount(*match.groups())
    if not (result["price_min"] or result["price_max"]) and (match := text.drop(_PRICE_ONLY)):
        result["price_max"] = _amount(*match.groups())


def _parse_references(text):
    if match := text.drop(_FIRST_N):
        count = next((group for group in match.groups() if group), "two")
        return list(range(1, (_NUMBERS.get(count) or int(count)) + 1))
    references = []
    while match := text.drop(_POSITION):
        references.append(int(match[1]))
    while match := text.drop(_ORDINAL):
        references.append(_ORDINALS[match[1]])
    return references


def _parse_item(segment, brands):
    item = new_item()
    text = _Text(segment)
    if match := text.drop(_PACK):
        item["pack_size"] = int(match[1] or match[2])
    if match := text.drop(_PEOPLE):
        item["people"] = int(match[1])
    item["broad"] = bool(_BROAD.search(text.text))
    while match := text.drop(_USE):
        item["uses"].append(match[1] or match[2])
    words = []
    for token in tokenize(text.text):
        if token.isdecimal() or token in _NUMBERS:
            item["quantity"] = item["quantity"] or int(_NUMBERS.get(token) or token)
        elif re.fullmatch(r"\d+\.\d+", token) or _is_stop(token) or len(token) == 1:
            continue
        elif key := lexicon_key("color", token):
            item["colors"].append(key)
        elif key := lexicon_key("material", token):
            item["materials"].append(key)
        elif key := lexicon_key("size", token):
            item["sizes"].append(key)
        elif stem(token) in brands:
            item["brands"].append(token)
        else:
            words.append(token)
    if words:
        item["phrases"] = [" ".join(words)]
    return item


def _parse_items(text, brands, known_phrases):
    words = " ".join(token for token in tokenize(text) if not _is_stop(token) or token in ("and", "و"))
    if words in known_phrases:
        # A shop category such as "Kitchen & Dining" is one request, not two.
        return [new_item(phrases=[words], broad=True)]
    items, pending = [], None
    for segment in _SPLIT.split(text):
        item = _parse_item(segment, brands)
        if pending:
            for key in ("colors", "materials", "sizes", "brands", "uses"):
                item[key] = pending[key] + item[key]
            item["quantity"] = item["quantity"] or pending["quantity"]
            item["pack_size"] = item["pack_size"] or pending["pack_size"]
            item["people"] = item["people"] or pending["people"]
            pending = None
        if item["phrases"]:
            items.append(item)
        elif any(item[key] for key in ("colors", "materials", "sizes", "brands", "uses", "quantity", "pack_size", "people")):
            pending = item  # "red and blue markers": wait for the product
    if pending:
        if not items:
            return [pending]
        last = items[-1]
        for key in ("colors", "materials", "sizes", "brands", "uses"):
            last[key] += pending[key]
        last["quantity"] = last["quantity"] or pending["quantity"]
        last["pack_size"] = last["pack_size"] or pending["pack_size"]
        last["people"] = last["people"] or pending["people"]
    return items


def _merge(previous, result):
    """Apply a follow-up ("only in blue", "under 2 KWD") to the previous request."""
    merged = copy.deepcopy(previous)
    merged.update(intent="search", pick=None, references=[])
    merged.pop("cheaper", None)
    for key in ("price_min", "price_max"):
        merged[key] = result[key] or merged[key]
    if merged["price_min"] and merged["price_max"] and merged["price_min"] >= merged["price_max"]:
        # "under 5 KD", then "above 5 KD": they changed their mind, the old limit goes.
        merged.update(price_min=result["price_min"], price_max=result["price_max"])
    for key in ("in_stock", "on_sale"):
        merged[key] = result[key] or merged[key]
    if result["sort"] != "relevance":
        merged["sort"] = result["sort"]
    new = result["items"][0] if result["items"] else None
    for item in merged["items"] if new else ():
        for key in ("colors", "sizes", "materials", "brands", "pack_size", "quantity", "people"):
            item[key] = new[key] or item[key]
        item["uses"] = list(dict.fromkeys(item["uses"] + new["uses"]))
        item["features"] = list(dict.fromkeys(item["features"] + new["phrases"]))
    if new and not merged["items"]:
        merged["items"] = [new]
    return merged


def parse(message, previous=None, has_results=False, brands=(), known_phrases=(), focus_price=None):
    """Return the request described by ``message`` (see ``intent.py``).

    :param previous: the request being refined, if any
    :param has_results: whether products are currently shown to the customer
    :param brands: stems of the known brand names
    :param known_phrases: normalized shop category names
    :param focus_price: lowest price shown, for "something cheaper"
    """
    text = _Text(re.sub(r"[?!\"“”]|\.(?=\s|$)", " ", normalize_text(message).replace("٫", ".")).strip())
    text.text = re.sub(r"\s+", " ", text.text)
    result = new_intent()
    if text.drop(_CHAT) and not tokenize(text.text):
        return new_intent(intent="chat")
    if _MORE.match(text.text):
        return new_intent(intent="more")
    if has_results and previous and focus_price and _CHEAPER.match(text.text):
        # Strictly below what is on screen, in the smallest coin of the currency.
        wish = _merge(previous, new_intent(price_max=round(focus_price - 0.001, 3), sort="price_asc"))
        return {**wish, "price_min": previous["price_min"], "cheaper": True}

    is_new = bool(_OPENING.search(text.text) or _NEW.search(text.text))
    while text.drop(_OPENING):
        pass
    _parse_prices(text, result)
    intent = next((name for name, pattern in (
        ("compare", _COMPARE), ("add_to_cart", _ADD), ("similar", _SIMILAR), ("related", _RELATED),
    ) if text.drop(pattern)), "search")
    if intent == "add_to_cart":
        text.drop(_CART)
    references = _parse_references(text) if has_results or intent != "search" else []
    while text.take(_DIMENSION):
        pass
    for sort, pattern in _SORTS:
        if text.drop(pattern):
            result["sort"] = sort
            break
    result["in_stock"] = bool(text.drop(_IN_STOCK))
    result["on_sale"] = bool(text.drop(_ON_SALE))
    only, ones = _ONLY.search(text.text), _ONES.search(text.text)
    designates = bool(_IT.search(text.text))
    items = _parse_items(text.text, brands, known_phrases)
    is_new = is_new and not (only or ones or designates)
    terms = [word for item in items for phrase in item["phrases"] for word in phrase.split()]

    if intent != "search":
        quantity = next((item["quantity"] for item in items if item["quantity"]), None)
        described = terms or any(item[key] for item in items for key in ("colors", "sizes", "materials"))
        result.update(intent=intent, items=items if described else [], references=references, quantity=quantity)
        return result

    result["items"] = items
    constrained = (
        any(item[key] for item in items for key in ("colors", "sizes", "materials", "brands", "pack_size", "uses", "people"))
        or result["price_min"] or result["price_max"] or result["in_stock"] or result["on_sale"]
    )
    if has_results and not terms and not constrained and not is_new:
        if pick := _PICKS.get(result["sort"]):
            return new_intent(intent="pick", pick=pick)
        if references or (designates and not items):
            return new_intent(intent="similar", references=references)
    if previous and has_results and not is_new:
        before = [word for item in previous["items"] for phrase in item["phrases"] for word in tokenize(phrase)]
        if not terms and (constrained or result["sort"] != "relevance"):
            return _merge(previous, result)
        new_terms = [t for t in terms if not any(word_matches(t, w) or word_matches(w, t) for w in before)]
        if terms and (only or ones) and (ones or len(new_terms) < len(terms)):
            items[0]["phrases"] = [" ".join(new_terms)] if new_terms else []
            result["items"] = items[:1]
            return _merge(previous, result)
    if not terms and not constrained and result["sort"] == "relevance":
        return new_intent(intent="chat")
    return result


def known_phrase(name):
    """A category name, the way ``_parse_items`` compares it."""
    return " ".join(token for token in tokenize(name) if not _is_stop(token) or token in ("and", "و"))


def pack_sizes(text):
    """Pack sizes stated in a product text: "set of 4", "2 Pcs", "طقم 4"."""
    text = normalize_text(text)
    sizes = {int(match[1] or match[2]) for match in _PACK.finditer(text)}
    if re.search(r"\bpair of\b|قطعتان|قطعتين|زوج", text):
        sizes.add(2)
    return sizes - {0}


def is_small_talk(message):
    return bool(_CHAT.match(normalize_text(message))) and parse(message)["intent"] == "chat"
