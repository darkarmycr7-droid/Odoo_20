"""The structured request: the only thing the AI provider is asked to produce.

The product search reads nothing else, so a provider can be replaced without
touching it. The rule-based parser (``rules.py``) returns the same structure.
"""

INTENTS = ("search", "pick", "add_to_cart", "compare", "similar", "related", "more", "chat")
SORTS = ("relevance", "price_asc", "price_desc", "best_selling", "newest", "rating")
PICKS = ("cheapest", "most_expensive", "best_selling", "best_rated")

_TEXTS = ("phrases", "features", "uses", "colors", "sizes", "materials", "brands")
_LIMITS = {"items": 6, "texts": 12, "length": 60, "quantity": 999, "references": 6}


def new_item(**values):
    return {
        **{key: [] for key in _TEXTS},
        "category_ids": [], "broad": False, "pack_size": None, "quantity": None, "people": None, **values,
    }


def new_intent(**values):
    return {
        "intent": "search", "items": [], "price_min": None, "price_max": None,
        "in_stock": False, "on_sale": False, "sort": "relevance", "pick": None,
        "references": [], "quantity": None, **values,
    }


def _nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def json_schema():
    texts = {"type": "array", "items": {"type": "string"}}
    integers = {"type": "array", "items": {"type": "integer"}}

    def strict(properties):
        return {
            "type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False,
        }

    return strict({
        "intent": {"type": "string", "enum": list(INTENTS)},
        "items": {"type": "array", "items": strict({
            **{key: texts for key in _TEXTS},
            "category_ids": integers,
            "broad": {"type": "boolean"},
            "pack_size": _nullable({"type": "integer"}),
            "quantity": _nullable({"type": "integer"}),
            "people": _nullable({"type": "integer"}),
        })},
        "price_min": _nullable({"type": "number"}),
        "price_max": _nullable({"type": "number"}),
        "in_stock": {"type": "boolean"},
        "on_sale": {"type": "boolean"},
        "sort": {"type": "string", "enum": list(SORTS)},
        "pick": _nullable({"type": "string", "enum": list(PICKS)}),
        "references": integers,
        "quantity": _nullable({"type": "integer"}),
    })


def _number(value):
    valid = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value < 1e7
    return float(value) if valid else None


def _integer(value, maximum=_LIMITS["quantity"]):
    number = _number(value)
    return min(int(number), maximum) if number and number >= 1 else None


def _list(value):
    return value if isinstance(value, list) else []


def clean_intent(raw, category_ids=()):
    """Rebuild a request from untrusted data: known keys, types and sizes only."""
    raw = raw if isinstance(raw, dict) else {}
    items = []
    for data in _list(raw.get("items"))[:_LIMITS["items"]]:
        if not isinstance(data, dict):
            continue
        item = new_item(
            broad=data.get("broad") is True,
            pack_size=_integer(data.get("pack_size")),
            quantity=_integer(data.get("quantity")),
            people=_integer(data.get("people")),
            category_ids=[c for c in _list(data.get("category_ids")) if c in category_ids],
        )
        for key in _TEXTS:
            texts = [t.strip()[:_LIMITS["length"]] for t in _list(data.get(key)) if isinstance(t, str)]
            item[key] = list(dict.fromkeys(filter(None, texts)))[:_LIMITS["texts"]]
        items.append(item)
    price_min, price_max = _number(raw.get("price_min")), _number(raw.get("price_max"))
    if price_min and price_max and price_min > price_max:
        price_min, price_max = price_max, price_min

    def choice(key, allowed, default):
        return raw.get(key) if raw.get(key) in allowed else default

    return new_intent(
        intent=choice("intent", INTENTS, "search"),
        items=items,
        price_min=price_min or None,
        price_max=price_max or None,
        in_stock=raw.get("in_stock") is True,
        on_sale=raw.get("on_sale") is True,
        sort=choice("sort", SORTS, "relevance"),
        pick=choice("pick", PICKS, None),
        references=[r for r in map(_integer, _list(raw.get("references"))) if r][:_LIMITS["references"]],
        quantity=_integer(raw.get("quantity")),
    )
