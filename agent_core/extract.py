"""Deterministic entity extraction and grounding checks. Pure, stdlib-only.
Only ever inspects literal text passed in from customer ('user') turns — never order notes or tool output."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from agent_core.normalize import normalize_text

REFUND_AMOUNT_ANCHORS = (
    # English
    "refund", "back", "return", "want back", "give back",
    # Hinglish/Hindi
    "wapas", "vapas", "chahiye", "paisa", "paise", "refund karo", "vapis",
)

_EN_WORD_NUMBERS: dict[str, int] = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_HI_WORD_NUMBERS: dict[str, int] = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "panch": 5, "paanch": 5,
    "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "barah": 12, "bees": 20, "tees": 30, "chalis": 40,
    "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
}
_WORD_NUMBERS: dict[str, int] = {**_EN_WORD_NUMBERS, **_HI_WORD_NUMBERS}
_MULTIPLIERS_EN: dict[str, int] = {"hundred": 100, "thousand": 1000}
_MULTIPLIERS_HI: dict[str, int] = {"sau": 100, "hazar": 1000, "hazaar": 1000, "lakh": 100000, "lac": 100000}
_MULTIPLIERS: dict[str, int] = {**_MULTIPLIERS_EN, **_MULTIPLIERS_HI}

_OCR_DIGIT_MAP = str.maketrans({"O": "0", "I": "1", "L": "1"})
_RE_ORDER_ID = re.compile(r"\bBL\s*-?\s*[0-9OoIiLl]{3,}\b", re.IGNORECASE)
_RE_DATE = re.compile(r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b")
_RE_AMOUNT = re.compile(
    r"(?:(?:₹|rs\.?|inr)\s*)?(?<!\w)(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(k\b|lakh\b|lac\b|/-|rupees?\b|rs\.?\b|inr\b)?",
    re.IGNORECASE,
)
_RE_CORRECTION = re.compile(
    r"\b(?:i\s+meant|meant|sorry|actually|not\s+that|not\s+bl|galti\s+se|galat|instead|correction)\b",
    re.IGNORECASE,
)


def normalize_order_id(raw: str) -> str:
    """Canonicalize an order id candidate to 'BL-NNNNN' shape, fixing OCR look-alikes in digits only."""
    if not isinstance(raw, str):
        return ""
    s = re.sub(r"\s+", "", raw.strip().upper())
    if not s.startswith("BL"):
        return s
    suffix = s[2:].lstrip("-")
    fixed = suffix.translate(_OCR_DIGIT_MAP)
    return f"BL-{fixed}" if fixed else s


def extract_order_ids(message_text: str) -> list[str]:
    """Find every order-id-shaped token in literal message_text, normalized and deduplicated in order."""
    if not isinstance(message_text, str) or not message_text:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for m in _RE_ORDER_ID.finditer(message_text):
        oid = normalize_order_id(m.group(0))
        if oid and oid not in seen:
            seen.add(oid)
            out.append(oid)
    return out


def _mask_non_amounts(text: str) -> str:
    """Replace order-id and date spans with spaces so their digits are never parsed as amounts."""
    chars = list(text)
    for pattern in (_RE_ORDER_ID, _RE_DATE):
        for m in pattern.finditer(text):
            for i in range(m.start(), m.end()):
                chars[i] = " "
    return "".join(chars)


def parse_word_number(text: str) -> Decimal | None:
    """Scan `text` token by token for a spelled-out number phrase (English, Hinglish, or mixed with digits)."""
    if not isinstance(text, str) or not text.strip():
        return None
    raw_tokens = re.findall(r"[A-Za-z0-9]+", normalize_text(text).lower())
    total = 0
    current = 0
    saw_word = False
    in_phrase = False

    for tok in raw_tokens:
        if tok in ("and", "aur") and in_phrase:
            continue
        if tok in _WORD_NUMBERS:
            current += _WORD_NUMBERS[tok]
            saw_word = True
            in_phrase = True
        elif tok in _MULTIPLIERS:
            mult = _MULTIPLIERS[tok]
            current = (current if current > 0 else 1) * mult
            if mult >= 1000:
                total += current
                current = 0
            saw_word = True
            in_phrase = True
        elif tok.isdigit() and in_phrase:
            current += int(tok)
        elif in_phrase:
            break

    if not saw_word:
        return None
    return Decimal(str(total + current))


def extract_amounts(message_text: str) -> list[Decimal]:
    """Find every money-amount-shaped token in message_text as deduplicated Decimals in order."""
    if not isinstance(message_text, str) or not message_text:
        return []
    masked = _mask_non_amounts(message_text)
    seen: set[Decimal] = set()
    out: list[Decimal] = []
    remaining_chars = list(masked)
    unit_matched = False
    for m in _RE_AMOUNT.finditer(masked):
        num_str = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        try:
            val = Decimal(num_str)
        except InvalidOperation:
            continue
        if unit == "k":
            val *= Decimal("1000")
            unit_matched = True
        elif unit in ("lakh", "lac"):
            val *= Decimal("100000")
            unit_matched = True
        if unit:
            for i in range(m.start(), m.end()):
                remaining_chars[i] = " "
        if val not in seen:
            seen.add(val)
            out.append(val)

    # Scan remaining text for word-based number phrases (avoiding double-parsing unit matches like "2 lakh").
    word_src = "".join(remaining_chars) if unit_matched else masked
    word_amt = parse_word_number(word_src)
    if word_amt is not None:
        # If a word-number phrase absorbed a bare trailing digit (e.g. "panch sau 99" -> 599), prefer 599.
        if not unit_matched and out and word_amt > out[-1]:
            return [word_amt]
        if word_amt not in seen:
            seen.add(word_amt)
            out.append(word_amt)
    return out


def _user_texts(messages: list[dict]) -> list[str]:
    if not isinstance(messages, list):
        return []
    return [
        m["content"]
        for m in messages
        if isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), str)
    ]


def find_correction_order_id(messages: list[dict]) -> str | None:
    """Scan user turns (most recent first) for an explicit correction phrase naming a different order id."""
    turns = _user_texts(messages)
    for idx in range(len(turns) - 1, -1, -1):
        text = turns[idx]
        if not _RE_CORRECTION.search(text):
            continue
        ids_in_turn = extract_order_ids(text)
        if not ids_in_turn:
            continue
        candidate = ids_in_turn[-1]
        earlier_ids = {oid for t in turns[:idx] for oid in extract_order_ids(t)} | set(ids_in_turn[:-1])
        if earlier_ids and candidate not in earlier_ids:
            return candidate
        if not earlier_ids:
            return candidate
    return None


def working_order_id(messages: list[dict]) -> str | None:
    """Return the active order id from user turns only (corrections first, else most recent user mention)."""
    corrected = find_correction_order_id(messages)
    if corrected is not None:
        return corrected
    for text in reversed(_user_texts(messages)):
        ids = extract_order_ids(text)
        if ids:
            return ids[0]
    return None


def _anchor_token_positions(tokens: list[str]) -> list[int]:
    positions: list[int] = []
    joined_pairs = {f"{tokens[i]} {tokens[i + 1]}": i for i in range(len(tokens) - 1)}
    for anchor in REFUND_AMOUNT_ANCHORS:
        if " " in anchor and anchor in joined_pairs:
            positions.append(joined_pairs[anchor])
        elif " " not in anchor:
            for idx, tok in enumerate(tokens):
                if tok == anchor:
                    positions.append(idx)
    return positions


def working_amount(messages: list[dict]) -> Decimal | None:
    """Return the refund amount from the most recent customer turn naming an amount.

    When multiple amounts appear in that turn, prefer the single amount within 6 tokens of
    REFUND_AMOUNT_ANCHORS; otherwise fall back to the last-mentioned amount.
    """
    for text in reversed(_user_texts(messages)):
        amounts = extract_amounts(text)
        if not amounts:
            continue
        if len(amounts) == 1:
            return amounts[0]

        masked = _mask_non_amounts(text)
        tokens = re.findall(r"[A-Za-z]+|-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", normalize_text(masked).lower())
        anchors = _anchor_token_positions(tokens)
        if anchors:
            amt_positions: list[tuple[Decimal, int]] = []
            for m in _RE_AMOUNT.finditer(masked):
                num_str = m.group(1).replace(",", "")
                unit = (m.group(2) or "").lower()
                try:
                    val = Decimal(num_str)
                except InvalidOperation:
                    continue
                if unit == "k":
                    val *= Decimal("1000")
                elif unit in ("lakh", "lac"):
                    val *= Decimal("100000")
                prefix_tokens = len(re.findall(r"[A-Za-z]+|-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", masked[:m.start()]))
                amt_positions.append((val, prefix_tokens))

            near = [val for val, pos in amt_positions if any(abs(pos - a) <= 6 for a in anchors)]
            if len(near) == 1:
                return near[0]
        return amounts[-1]
    return None


def is_grounded(candidate: str, messages: list[dict]) -> bool:
    """True iff candidate (order id or amount string) appears in customer ('user') turns after normalization."""
    if not isinstance(candidate, str) or not candidate.strip():
        return False
    user_turns = _user_texts(messages)
    if not user_turns:
        return False

    cand_ids = extract_order_ids(candidate)
    if cand_ids:
        target_id = cand_ids[0]
        return any(target_id in extract_order_ids(t) for t in user_turns)

    cand_amounts = extract_amounts(candidate)
    if not cand_amounts:
        return False
    target_amt = cand_amounts[0]
    return any(amt == target_amt for t in user_turns for amt in extract_amounts(t))
