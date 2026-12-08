"""Deterministic entity extraction and grounding checks. Pure, stdlib-only.
Only ever inspects literal text passed in from customer ('user') turns — never order notes or tool output."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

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


def extract_amounts(message_text: str) -> list[Decimal]:
    """Find every money-amount-shaped token in message_text as deduplicated Decimals in order."""
    if not isinstance(message_text, str) or not message_text:
        return []
    masked = _mask_non_amounts(message_text)
    seen: set[Decimal] = set()
    out: list[Decimal] = []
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
        if val not in seen:
            seen.add(val)
            out.append(val)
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


def working_amount(messages: list[dict]) -> Decimal | None:
    """Return the most recent amount mentioned in user turns (last amount in turn if multiple), or None."""
    for text in reversed(_user_texts(messages)):
        amounts = extract_amounts(text)
        if amounts:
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
