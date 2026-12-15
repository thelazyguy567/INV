"""
Unified currency detection and metadata.

Previously currency logic was duplicated and inconsistent across
``field_mapper`` (regex), ``llama_extractor`` (prompt), and the frontend — with
only 5 codes and KWD missing from the LLM prompt. This module is the single
source of truth: a broad symbol/keyword map, one detection function, and helpers
the LLM prompt and validators share.

Detection is deliberately conservative: it returns a currency only on a
reasonably specific signal (ISO code, unambiguous symbol, or currency word) and
otherwise falls back to the supplied default (INR, to preserve existing
behaviour for Indian GST invoices).
"""
from __future__ import annotations

import re
from typing import Optional

# ISO 4217 code -> (symbols, keywords). Order matters only for display; detection
# scans all entries. Symbols that are ambiguous across currencies ($, £-like) are
# handled with extra disambiguation below.
CURRENCIES: dict[str, dict] = {
    "INR": {"symbols": ["₹", "rs.", "rs ", "inr"], "keywords": ["rupee", "rupees", "inr"]},
    "USD": {"symbols": ["us$", "usd", "$"], "keywords": ["dollar", "dollars", "usd"]},
    "EUR": {"symbols": ["€", "eur"], "keywords": ["euro", "euros", "eur"]},
    "GBP": {"symbols": ["£", "gbp"], "keywords": ["pound", "sterling", "gbp"]},
    "JPY": {"symbols": ["¥", "jpy"], "keywords": ["yen", "jpy"]},
    "CNY": {"symbols": ["cny", "rmb", "元", "人民币"], "keywords": ["yuan", "renminbi", "cny", "rmb"]},
    "AED": {"symbols": ["aed", "د.إ", "dhs", "dh "], "keywords": ["dirham", "dirhams", "aed"]},
    "SAR": {"symbols": ["sar", "ر.س", "﷼"], "keywords": ["riyal", "saudi riyal", "sar"]},
    "QAR": {"symbols": ["qar", "ر.ق"], "keywords": ["qatari riyal", "qar"]},
    "KWD": {"symbols": ["kwd", "د.ك", "k.d."], "keywords": ["kuwaiti dinar", "dinar", "kwd"]},
    "BHD": {"symbols": ["bhd", ".د.ب", "b.d."], "keywords": ["bahraini dinar", "bhd"]},
    "IQD": {"symbols": ["iqd", "د.ع"], "keywords": ["iraqi dinar", "iqd"]},
    "JOD": {"symbols": ["jod", "د.أ", "j.d."], "keywords": ["jordanian dinar", "jod"]},
    "TND": {"symbols": ["tnd", "د.ت", "d.t."], "keywords": ["tunisian dinar", "tnd"]},
    "DZD": {"symbols": ["dzd", "د.ج", "d.a."], "keywords": ["algerian dinar", "dzd"]},
    "LYD": {"symbols": ["lyd", "د.ل", "l.d."], "keywords": ["libyan dinar", "lyd"]},
    "OMR": {"symbols": ["omr", "ر.ع."], "keywords": ["omani rial", "omr"]},
    "AUD": {"symbols": ["a$", "au$", "aud"], "keywords": ["australian dollar", "aud"]},
    "CAD": {"symbols": ["c$", "ca$", "cad"], "keywords": ["canadian dollar", "cad"]},
    "SGD": {"symbols": ["s$", "sgd"], "keywords": ["singapore dollar", "sgd"]},
    "CHF": {"symbols": ["chf", "fr."], "keywords": ["swiss franc", "chf"]},
    "ZAR": {"symbols": ["zar"], "keywords": ["rand", "zar"]},
    "HKD": {"symbols": ["hk$", "hkd"], "keywords": ["hong kong dollar", "hkd"]},
    "NZD": {"symbols": ["nz$", "nzd"], "keywords": ["new zealand dollar", "nzd"]},
    "THB": {"symbols": ["฿", "thb"], "keywords": ["baht", "thb"]},
    "MYR": {"symbols": ["rm", "myr"], "keywords": ["ringgit", "myr"]},
}

# Display symbol per currency (for formatting / prompts).
DISPLAY_SYMBOL: dict[str, str] = {
    "INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥", "CNY": "¥",
    "AED": "AED", "SAR": "SAR", "QAR": "QAR", "KWD": "KWD", "BHD": "BHD",
    "IQD": "IQD", "JOD": "JOD", "TND": "TND", "DZD": "DZD", "LYD": "LYD",
    "OMR": "OMR", "AUD": "A$", "CAD": "C$", "SGD": "S$", "CHF": "CHF",
    "ZAR": "R", "HKD": "HK$", "NZD": "NZ$", "THB": "฿", "MYR": "RM",
}

SUPPORTED_CODES = list(CURRENCIES.keys())

_ISO_RE = re.compile(r"\b([A-Z]{3})\b")


def detect_currency(text: str, default: str = "INR") -> str:
    """
    Detect the invoice currency from raw text.

    Strategy (most to least specific):
      1. Explicit 3-letter ISO code that we support.
      2. Currency keyword (rupee, dollar, dirham, ...).
      3. Unambiguous symbol. The bare ``$`` maps to USD only if no more specific
         dollar variant (A$, C$, S$, HK$, NZ$) matched first.

    Returns ``default`` when no clear signal is found.
    """
    if not text:
        return default

    lower = text.lower()

    # 1. Explicit ISO codes (highest confidence). Count occurrences; pick the
    #    supported code that appears, preferring non-default so an explicit
    #    "USD" on an otherwise INR-looking doc still wins.
    iso_hits = [c for c in _ISO_RE.findall(text) if c in CURRENCIES]
    if iso_hits:
        for c in iso_hits:
            if c != default:
                return c
        return iso_hits[0]

    # 2. Keywords. Use word boundaries so a currency word isn't matched as a
    #    substring of an unrelated word (e.g. ZAR's "rand" inside "grand total").
    for code, meta in CURRENCIES.items():
        for kw in meta["keywords"]:
            if re.search(rf"\b{re.escape(kw)}\b", lower):
                return code

    # 3. Symbols — scan specific (multi-char) before bare "$".
    #    Collect matches, then resolve ambiguity.
    symbol_matches: list[str] = []
    for code, meta in CURRENCIES.items():
        for sym in meta["symbols"]:
            if len(sym) == 1:  # single-char symbols handled below
                continue
            if sym in lower:
                symbol_matches.append(code)
                break
    if symbol_matches:
        for c in symbol_matches:
            if c != default:
                return c
        return symbol_matches[0]

    # Single-char symbols (₹ € £ ¥ ฿ and bare $).
    single = {"₹": "INR", "€": "EUR", "£": "GBP", "฿": "THB"}
    for sym, code in single.items():
        if sym in text:
            return code
    if "¥" in text:
        # ¥ is shared by JPY and CNY; prefer JPY unless CNY keywords seen.
        return "CNY" if ("rmb" in lower or "yuan" in lower or "人民币" in text) else "JPY"
    if "$" in text:
        return "USD"

    return default


def display_symbol(code: str) -> str:
    return DISPLAY_SYMBOL.get((code or "").upper(), code or "")


def is_supported(code: str) -> bool:
    return (code or "").upper() in CURRENCIES


def normalize(code: str, default: str = "INR") -> str:
    """Normalize a possibly-messy currency string to a supported ISO code."""
    if not code:
        return default
    c = code.strip().upper()
    return c if c in CURRENCIES else default


def prompt_hint() -> str:
    """Comma-separated supported codes for injection into the LLM system prompt."""
    return "/".join(SUPPORTED_CODES)
