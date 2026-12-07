"""Output guard / verifier: ensures replies only assert facts present in the allowed-facts set."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from agent_core.extract import extract_amounts, extract_order_ids

_RE_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _canon_num(d: Decimal) -> str:
    s = format(d, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def collect_fact_strings(facts: dict) -> set[str]:
    """Flatten `facts` into normalized string tokens allowed in a rendered reply."""
    allowed: set[str] = set()

    def _walk(val: object) -> None:
        if val is None or isinstance(val, bool):
            return
        if isinstance(val, dict):
            for v in val.values():
                _walk(v)
            return
        if isinstance(val, (list, tuple, set, frozenset)):
            for v in val:
                _walk(v)
            return
        if isinstance(val, Decimal):
            allowed.add(str(val))
            allowed.add(_canon_num(val))
            return
        if isinstance(val, (int, float)):
            try:
                allowed.add(str(val))
                allowed.add(_canon_num(Decimal(str(val))))
            except InvalidOperation:
                pass
            return
        text = str(val)
        allowed.add(text)
        for oid in extract_order_ids(text):
            allowed.add(oid)
        for amt in extract_amounts(text):
            allowed.add(_canon_num(amt))

    _walk(facts)
    return allowed


def find_sensitive_tokens(text: str) -> set[str]:
    """Return every order-id, ISO date, and standalone number/amount token asserted in `text`."""
    if not isinstance(text, str) or not text:
        return set()
    tokens: set[str] = set()
    tokens.update(extract_order_ids(text))
    tokens.update(_RE_ISO_DATE.findall(text))
    for amt in extract_amounts(text):
        tokens.add(_canon_num(amt))
    return tokens


def verify_reply(text: str, facts: dict) -> bool:
    """True iff every sensitive token in `text` traces to `collect_fact_strings(facts)`."""
    if not isinstance(text, str) or not text.strip():
        return False
    allowed = collect_fact_strings(facts or {})
    return find_sensitive_tokens(text).issubset(allowed)
