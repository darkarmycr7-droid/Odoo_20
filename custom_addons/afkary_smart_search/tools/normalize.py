"""Text normalization shared by the stored search keys and the queries.

The same function is applied to product/category names (when the search keys
are computed) and to what the customer types, so that spelling variants meet
in the middle. Product names themselves are never modified.
"""

import re
import unicodedata

# Arabic diacritics (tashkeel: fathatan..sukun), superscript alef, Quranic marks.
_ARABIC_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭ]")
_TATWEEL = "ـ"

_CHAR_MAP = str.maketrans({
    # Alef variants -> bare alef
    "أ": "ا",  # أ
    "إ": "ا",  # إ
    "آ": "ا",  # آ
    "ٱ": "ا",  # ٱ
    # Alef maqsura -> ya, ta marbuta -> ha
    "ى": "ي",  # ى
    "ة": "ه",  # ة
    # Hamza carriers
    "ؤ": "و",  # ؤ
    "ئ": "ي",  # ئ
    # Persian/Urdu letters sometimes typed on Arabic keyboards
    "ی": "ي",  # ی
    "ک": "ك",  # ک
    # Arabic-Indic and Eastern Arabic-Indic digits -> ASCII
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
    # Arabic punctuation
    "،": ",",  # ،
    "؛": ";",  # ؛
    "؟": "?",  # ؟
})

_SPACES = re.compile(r"\s+")
_LATIN_MARKS = re.compile("[̀-ͯ]")

ARABIC_DEFINITE = "ال"  # "ال" after normalization


def normalize_text(value):
    """Return a lowercase, accent/diacritic-free, Arabic-unified form of value."""
    if not value:
        return ""
    text = str(value)
    text = _ARABIC_MARKS.sub("", text).replace(_TATWEEL, "")
    text = text.translate(_CHAR_MAP)
    # Latin accents (café -> cafe); NFKD also splits ligatures like "ﻻ".
    text = unicodedata.normalize("NFKD", text)
    text = _LATIN_MARKS.sub("", text)
    text = unicodedata.normalize("NFKC", text)
    # NFKC can recompose Arabic presentation forms into hamza letters again.
    text = _ARABIC_MARKS.sub("", text).translate(_CHAR_MAP)
    return _SPACES.sub(" ", text.casefold()).strip()


def term_variants(term):
    """Normalized spellings to try for one query word.

    Besides the normalized word itself, an Arabic word starting with the
    definite article "ال" is also tried without it ("الالعاب" -> "العاب"),
    since product names are often written without the article.
    """
    norm = normalize_text(term)
    if not norm:
        return []
    variants = [norm]
    if norm.startswith(ARABIC_DEFINITE) and len(norm) >= 5:
        variants.append(norm[2:])
    return variants
