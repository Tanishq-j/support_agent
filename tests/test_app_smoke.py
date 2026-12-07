"""Isolated smoke tests for Phase 9 app/db.py and approval bridge."""
import sqlite3
import threading
import time

from app.db import init_db, make_app_approve


def test_init_db_creates_all_tables(tmp_path):
    db_file = tmp_path / "test.db"
    init_db(str(db_file))
    with sqlite3.connect(db_file) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    expected = {
        "conversations",
        "messages",
        "decision_traces",
        "pending_approvals",
        "handoff_tickets",
        "duplicate_claim_ledger",
    }
    assert expected.issubset(tables)


def test_make_app_approve_times_out_to_false(tmp_path):
    db_file = tmp_path / "test.db"
    init_db(str(db_file))
    approve = make_app_approve(str(db_file), "conv-1", poll_interval=0.05, timeout_seconds=0.2)
    assert approve({"order_id": "BL-10001", "amount": 599.0, "reason": "damaged"}) is False


def test_make_app_approve_resolves_when_flipped(tmp_path):
    db_file = tmp_path / "test.db"
    init_db(str(db_file))
    approve = make_app_approve(str(db_file), "conv-2", poll_interval=0.05, timeout_seconds=2.0)

    def _flip():
        time.sleep(0.1)
        with sqlite3.connect(db_file) as conn:
            conn.execute("UPDATE pending_approvals SET status = 'approved' WHERE conversation_id = 'conv-2'")

    t = threading.Thread(target=_flip, daemon=True)
    t.start()
    assert approve({"order_id": "BL-10001", "amount": 599.0, "reason": "damaged"}) is True
