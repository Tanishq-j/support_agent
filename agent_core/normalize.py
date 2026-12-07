"""Text normalization and language tagging. Pure, deterministic, stdlib-only."""
from __future__ import annotations

import re
import unicodedata

HINGLISH_MARKERS = frozenset({
    # Deliberately a small, high-frequency function-word list — not a dictionary. Extend based on real
    # misclassifications found in Phase 7/8 testing, not speculatively.
    "hai", "hain", "nahi", "nahin", "kya", "kyun", "kyon", "mera", "meri", "mujhe", "mujhko", "chahiye",
    "kar", "karo", "kijiye", "kijiyega", "raha", "rahi", "rha", "rhi", "kab", "kahan", "kaha", "batao",
    "bataiye", "please", "plz", "bhai", "yaar", "sir", "madam", "paisa", "paise", "wapas", "vapas", "order",
    "refund", "abhi", "jaldi", "bohot", "bahut", "accha", "theek", "thik", "dhanyavad", "shukriya", "arre",
    "aur", "lekin", "par", "toh", "hoga", "hogi", "diya", "milega", "milegi",
})

# English words included in HINGLISH_MARKERS for Hinglish frequency counting; alone they don't imply Hinglish.
_ENGLISH_LOANWORDS = frozenset({"order", "refund", "please", "plz", "sir", "madam"})
_RE_ALPHA_RUN = re.compile(r"([^\W\d_])\1{2,}", re.UNICODE)
_RE_WHITESPACE = re.compile(r"\s+")
_RE_LATIN_WORD = re.compile(r"[A-Za-z]+")


def normalize_text(text: str) -> str:
    """Clean a customer message for downstream processing, WITHOUT destroying meaning."""
    if not isinstance(text, str):
        return ""
    s = unicodedata.normalize("NFKC", text)
    # Strip invisible formatting characters (zero-width space/joiners, BOM, soft hyphen, etc.).
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = _RE_ALPHA_RUN.sub(r"\1\1", s)
    return _RE_WHITESPACE.sub(" ", s).strip()


def _is_devanagari(ch: str) -> bool:
    return "\u0900" <= ch <= "\u097f"


def detect_language_tag(text: str) -> str:
    """Return one of: "en", "hi_deva", "hi_latn", "mixed".

    Measured heuristic (see RESEARCH.md section 2): Devanagari detection is exact; Latin-script
    Hinglish detection uses HINGLISH_MARKERS with a 0.15 token-fraction threshold (requiring at least
    one non-loanword Hindi marker so pure English like "refund my order please" stays "en").
    """
    s = normalize_text(text)
    if not s:
        return "en"

    has_deva = any(_is_devanagari(ch) for ch in s)
    has_latin = any("a" <= ch.lower() <= "z" for ch in s)
    if has_deva:
        return "mixed" if has_latin else "hi_deva"

    words = [w.lower() for w in _RE_LATIN_WORD.findall(s)]
    if not words:
        return "en"

    core_hits = sum(1 for w in words if w in HINGLISH_MARKERS and w not in _ENGLISH_LOANWORDS)
    if core_hits == 0:
        return "en"

    core_ratio = core_hits / len(words)
    total_ratio = sum(1 for w in words if w in HINGLISH_MARKERS) / len(words)
    if core_ratio >= 0.45:
        return "hi_latn"
    if total_ratio >= 0.15:
        return "mixed"
    return "en"
