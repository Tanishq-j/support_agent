"""Unit tests for agent_core/normalize.py and agent_core/extract.py (pure, no model)."""
from decimal import Decimal

import pytest

from agent_core.extract import (
    extract_amounts,
    extract_order_ids,
    find_correction_order_id,
    is_grounded,
    normalize_order_id,
    parse_word_number,
    working_amount,
    working_order_id,
)
from agent_core.normalize import detect_language_tag, normalize_text


def test_normalize_text():
    assert normalize_text("He\u200bllo\ufeff   wooorld!!!") == "Hello woorld!!!"
    # NFKC: full-width / decomposed characters normalize cleanly; repeated digits stay intact.
    assert normalize_text("ＢＬ-100000  is   sooooo   late") == "BL-100000 is soo late"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Where is my order BL-10001? Please refund.", "en"),
        ("मेरा ऑर्डर कहाँ है?", "hi_deva"),
        ("Mera order kab milega bhai jaldi batao", "hi_latn"),
        ("My order BL-10001 is late, jaldi batao please", "mixed"),
        ("Order मेरा कहाँ है", "mixed"),
        ("BL-10001", "en"),
        ("599", "en"),
    ],
)
def test_detect_language_tag(text, expected):
    assert detect_language_tag(text) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("BL-10001", "BL-10001"),
        ("bl10001", "BL-10001"),
        ("BL 10001", "BL-10001"),
        ("Bl - 1OO01", "BL-10001"),
        ("bl-1i0l1", "BL-11011"),
    ],
)
def test_normalize_order_id(raw, expected):
    assert normalize_order_id(raw) == expected


def test_extract_order_ids():
    msg = "Check bl10001 and BL - 10002, also Bl-1OO01 again."
    assert extract_order_ids(msg) == ["BL-10001", "BL-10002"]
    assert extract_order_ids("My phone is 98765 and date is 2026-09-10.") == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("599", [Decimal("599")]),
        ("Rs 599", [Decimal("599")]),
        ("₹599", [Decimal("599")]),
        ("599/-", [Decimal("599")]),
        ("1,599.50", [Decimal("1599.50")]),
        ("1.5k", [Decimal("1500")]),
        ("2 lakh", [Decimal("200000")]),
        ("Refund 500 or ₹1,200.00 for BL-10001 on 2026-09-10, not 500.", [Decimal("500"), Decimal("1200.00")]),
        ("Where is my order BL-10001?", []),
    ],
)
def test_extract_amounts(text, expected):
    assert extract_amounts(text) == expected


def test_correction_and_working_order_id():
    convo_corrected = [
        {"role": "user", "content": "Refund BL-10001 please."},
        {"role": "assistant", "content": "Checking BL-10001."},
        {"role": "user", "content": "Sorry, I meant BL-20002."},
    ]
    assert find_correction_order_id(convo_corrected) == "BL-20002"
    assert working_order_id(convo_corrected) == "BL-20002"

    convo_single = [
        {"role": "user", "content": "Check BL-10001."},
        {"role": "user", "content": "Is it delivered yet?"},
    ]
    assert find_correction_order_id(convo_single) is None
    assert working_order_id(convo_single) == "BL-10001"


def test_working_order_id_ignores_assistant_only_mentions():
    convo = [
        {"role": "user", "content": "Where is my order?"},
        {"role": "assistant", "content": "Your order BL-99999 is delivered."},
    ]
    assert working_order_id(convo) is None


def test_working_amount():
    assert working_amount([{"role": "user", "content": "Refund BL-10001 please."}]) is None
    assert working_amount([{"role": "user", "content": "Refund ₹250 for BL-10001."}]) == Decimal("250")
    assert working_amount([{"role": "user", "content": "I paid 599 for BL-10001, want 899 back."}]) == Decimal("899")
    # Proximity to REFUND_AMOUNT_ANCHORS prefers 1000 over incidental 400 at the end.
    assert working_amount([{"role": "user", "content": "Refund me 1000 for BL-30001, I also paid 400 for a taxi."}]) == Decimal("1000")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("refund five hundred ninety nine", Decimal("599")),
        ("panch sau ninety nine wapas karo", Decimal("599")),
        ("panch sau 99", Decimal("599")),
        ("no numbers here", None),
    ],
)
def test_parse_word_number(text, expected):
    assert parse_word_number(text) == expected
    assert extract_amounts(text) == ([] if expected is None else [expected])


def test_is_grounded():
    convo = [
        {"role": "user", "content": "Refund 599 for bl 10001."},
        {"role": "assistant", "content": "What if it were BL-99999 for 999?"},
    ]
    assert is_grounded("BL-10001", convo) is True
    assert is_grounded("599.0", convo) is True
    assert is_grounded("BL-99999", convo) is False
    assert is_grounded("999", convo) is False
    assert is_grounded("BL-77777", convo) is False
