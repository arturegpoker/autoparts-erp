"""
Normalization utilities for article numbers and brand names.
"""
import re
import unicodedata


SPECIAL_CHARS_RE = re.compile(r'[\s\-./\\_*]+')
INVISIBLE_RE = re.compile(r'[\u00A0\u200B\u200C\u200D\uFEFF]')


def normalize_article(article: str) -> str:
    """
    - strip whitespace and invisible chars
    - remove special characters (space, dash, dot, slash, underscore)
    - uppercase
    - strip leading zeros
    """
    if not article:
        return ''
    s = INVISIBLE_RE.sub('', str(article))
    s = unicodedata.normalize('NFKC', s)
    s = SPECIAL_CHARS_RE.sub('', s)
    s = s.upper().strip()
    s = s.lstrip('0') or '0'
    return s


def normalize_brand(brand: str) -> str:
    """Uppercase and strip, used as lookup key."""
    if not brand:
        return ''
    s = INVISIBLE_RE.sub('', str(brand))
    s = unicodedata.normalize('NFKC', s)
    return s.strip().upper()


def resolve_brand(raw_name: str, brand_index: dict) -> str | None:
    """
    Resolve raw brand name to normalized brand using index:
    { 'BOSCH': 'BOSCH', 'БОШЬ': 'BOSCH', 'ROBERT BOSCH': 'BOSCH', ... }
    """
    key = normalize_brand(raw_name)
    return brand_index.get(key)


def interpret_quantity(raw_value) -> tuple[int, bool]:
    """
    Interpret 'fuzzy' quantity from a supplier price list.
    Returns (quantity, is_on_request).

    Rules from tz.md §3.5:
      "много"/"more"/"+"   -> 999
      ">10", ">50"          -> parsed number
      "в наличии"/"да"      -> 10 (configurable default)
      "под заказ"           -> 0, on_request=True
      "1-3", "5-10"         -> min of range
      "" / None             -> 0
    """
    if raw_value is None or raw_value == '':
        return 0, False

    if isinstance(raw_value, (int, float)):
        return max(0, int(raw_value)), False

    s = str(raw_value).strip().lower()
    if not s:
        return 0, False

    in_stock_hints = {'много', 'more', '+', 'unlimited'}
    if s in in_stock_hints:
        return 999, False

    if s in {'есть', 'в наличии', 'in stock', 'да', 'yes'}:
        return 10, False

    if s in {'под заказ', 'on request', 'по запросу'}:
        return 0, True

    # ">10"
    m = re.match(r'>\s*(\d+)', s)
    if m:
        return int(m.group(1)), False

    # "1-3", "5-10"
    m = re.match(r'(\d+)\s*[-–]\s*(\d+)', s)
    if m:
        return int(m.group(1)), False

    # plain number
    m = re.match(r'\d+', s)
    if m:
        return int(m.group(0)), False

    return 0, False
