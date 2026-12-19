"""Word matching shared by the request parser and the product matcher."""

import re

from odoo.addons.afkary_smart_search.tools import normalize_text

_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+")
_ARABIC = re.compile("[؀-ۿ]")


def tokenize(value):
    return _TOKEN.findall(normalize_text(value))


def stem(token):
    """Very light stemming: plurals, the Arabic article and feminine endings."""
    if _ARABIC.match(token):
        for prefix in ("وال", "بال", "لل", "ال"):
            if token.startswith(prefix) and len(token) - len(prefix) >= 3:
                token = token[len(prefix):]
                break
        for suffix in ("ات", "ين", "ون", "ه"):
            if token.endswith(suffix) and len(token) - len(suffix) >= 3:
                return token[:-len(suffix)]
        return token
    if len(token) > 3:
        if token.endswith("ies"):
            token = token[:-3] + "y"
        elif token.endswith(("sses", "ches", "shes", "xes")):
            token = token[:-2]
        elif token.endswith("s") and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
    if len(token) > 6:
        token = token.replace("is", "iz")  # organiser / organizer
    return token


def word_matches(word, token):
    """Whether the customer's ``word`` designates ``token`` of a product text.

    "pen" must not find "pencil" or "pendant", while "lunch" may find "lunchbox".
    """
    word, token = stem(word), stem(token)
    return word == token or (len(word) >= 4 and token.startswith(word))


def phrase_matches(words, tokens):
    return bool(words) and all(any(word_matches(word, token) for token in tokens) for word in words)
