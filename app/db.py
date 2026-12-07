"""SQLite persistence and synchronous approval bridge for the optional Phase 9 app layer.
Never imported by support/ or agent_core/."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(path: str = "app/data.db") -> None:
    """Create app-layer SQLite tables if they don't exist."""
    db_file = Path(path)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_file) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                customer_email TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS decision_traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                understanding_source TEXT,
                intent TEXT,
                emotion TEXT,
                flags_json TEXT,
                working_order_id TEXT,
                working_amount TEXT,
                policy_reason TEXT,
                tool_calls_json TEXT,
                handoff_category TEXT,
                handoff_priority TEXT,
                final_reply TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pending_approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                order_id TEXT NOT NULL,
                amount REAL NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                resolved_at TEXT
            );
            CREATE TABLE IF NOT EXISTS handoff_tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS duplicate_claim_ledger (
                order_id TEXT NOT NULL,
                amount REAL NOT NULL,
                customer_email TEXT NOT NULL,
                conversation_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )


def save_trace(db_path: str, conversation_id: str, trace) -> None:
    """Persist an agent_core.trace.DecisionTrace into decision_traces."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO decision_traces (
                conversation_id, understanding_source, intent, emotion, flags_json,
                working_order_id, working_amount, policy_reason, tool_calls_json,
                handoff_category, handoff_priority, final_reply, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                getattr(trace, "understanding_source", ""),
                getattr(trace, "intent", ""),
                getattr(trace, "emotion", ""),
                json.dumps(list(getattr(trace, "flags", ()))),
                getattr(trace, "working_order_id", None),
                getattr(trace, "working_amount", None),
                getattr(trace, "policy_reason", None),
                json.dumps(getattr(trace, "tool_calls", []), default=str),
                getattr(trace, "handoff_category", None),
                getattr(trace, "handoff_priority", None),
                getattr(trace, "final_reply", ""),
                _now_iso(),
            ),
        )


def make_app_approve(
    db_path: str,
    conversation_id: str,
    poll_interval: float = 1.0,
    timeout_seconds: float = 120.0,
) -> Callable[[dict], bool]:
    """Return a synchronous approve(request) callable backed by SQLite polling.
    Defaults to False on timeout — never assumes yes."""

    def approve(request: dict) -> bool:
        now = _now_iso()
        with sqlite3.connect(db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO pending_approvals (conversation_id, order_id, amount, reason, status, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?)
                """,
                (
                    conversation_id,
                    str(request.get("order_id", "")),
                    float(request.get("amount", 0.0)),
                    str(request.get("reason", "")),
                    now,
                ),
            )
            row_id = cur.lastrowid

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            with sqlite3.connect(db_path) as conn:
                row = conn.execute(
                    "SELECT status FROM pending_approvals WHERE id = ?", (row_id,)
                ).fetchone()
            if row and row[0] == "approved":
                return True
            if row and row[0] == "rejected":
                return False
            time.sleep(min(poll_interval, max(0.01, deadline - time.monotonic())))

        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "UPDATE pending_approvals SET status = 'rejected', resolved_at = ? WHERE id = ? AND status = 'pending'",
                (_now_iso(), row_id),
            )
        return False

    return approve
