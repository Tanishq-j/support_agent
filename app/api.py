"""Minimal stdlib ThreadingHTTPServer API for the Phase 9 customer UI and staff dashboard.
Reads data/orders.json and data/policy.json via ToolBox.from_data()."""
from __future__ import annotations

import json
import mimetypes
import sqlite3
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from agent_core import trace as trace_mod
from app.db import init_db, make_app_approve, save_trace
from support.agent import handle
from support.tools import ToolBox

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR.parent / "data"
DEFAULT_DB = str(APP_DIR / "data.db")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _orders_by_id() -> dict[str, dict]:
    orders_path = DATA_DIR / "orders.json"
    if not orders_path.exists():
        return {}
    return {o["order_id"]: o for o in json.loads(orders_path.read_text(encoding="utf-8"))}


def make_handler(db_path: str = DEFAULT_DB):
    class AppHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload) -> None:
            body = json.dumps(payload, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _redirect(self, location: str) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def _serve_static(self, subdir: str, rel_path: str) -> None:
            target = (APP_DIR / subdir / (rel_path or "index.html")).resolve()
            base = (APP_DIR / subdir).resolve()
            if not str(target).startswith(str(base)) or not target.is_file():
                self._send_json(404, {"error": "not found"})
                return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/conversations":
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        """
                        SELECT c.id, c.customer_email, c.created_at,
                               (SELECT content FROM messages m WHERE m.conversation_id = c.id ORDER BY m.id DESC LIMIT 1) AS latest_message,
                               EXISTS(SELECT 1 FROM handoff_tickets h WHERE h.conversation_id = c.id AND h.status = 'open') AS has_open_handoff,
                               EXISTS(SELECT 1 FROM pending_approvals p WHERE p.conversation_id = c.id AND p.status = 'pending') AS has_pending_approval
                        FROM conversations c ORDER BY c.created_at DESC
                        """
                    ).fetchall()
                self._send_json(200, [dict(r) for r in rows])
                return

            if path.startswith("/api/conversations/"):
                cid = path.split("/api/conversations/", 1)[1].strip("/")
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    convo = conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone()
                    if not convo:
                        self._send_json(404, {"error": "conversation not found"})
                        return
                    msgs = [dict(r) for r in conn.execute("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id", (cid,)).fetchall()]
                    traces = [dict(r) for r in conn.execute("SELECT * FROM decision_traces WHERE conversation_id = ? ORDER BY id", (cid,)).fetchall()]
                self._send_json(200, {"conversation": dict(convo), "messages": msgs, "traces": traces})
                return

            if path == "/api/approvals":
                qs = parse_qs(parsed.query)
                status = (qs.get("status") or ["pending"])[0]
                orders = _orders_by_id()
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        """
                        SELECT p.*,
                               (SELECT content FROM messages m WHERE m.conversation_id = p.conversation_id AND m.role = 'user' ORDER BY m.id DESC LIMIT 1) AS latest_message
                        FROM pending_approvals p WHERE p.status = ? ORDER BY p.id DESC
                        """,
                        (status,),
                    ).fetchall()
                items = []
                for r in rows:
                    d = dict(r)
                    d["order"] = orders.get(d["order_id"])
                    items.append(d)
                self._send_json(200, items)
                return

            if path == "/api/handoffs":
                orders = _orders_by_id()
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        """
                        SELECT h.*,
                               c.customer_email,
                               (SELECT content FROM messages m WHERE m.conversation_id = h.conversation_id AND m.role = 'user' ORDER BY m.id DESC LIMIT 1) AS latest_message,
                               dt.understanding_source, dt.intent, dt.emotion, dt.flags_json,
                               dt.working_order_id, dt.working_amount, dt.policy_reason
                        FROM handoff_tickets h
                        LEFT JOIN conversations c ON c.id = h.conversation_id
                        LEFT JOIN decision_traces dt ON dt.id = COALESCE(
                            (SELECT id FROM decision_traces t WHERE t.conversation_id = h.conversation_id AND t.handoff_category = h.category ORDER BY t.id DESC LIMIT 1),
                            (SELECT id FROM decision_traces t WHERE t.conversation_id = h.conversation_id ORDER BY t.id DESC LIMIT 1)
                        )
                        ORDER BY h.priority ASC, h.id DESC
                        """
                    ).fetchall()
                    items = []
                    for r in rows:
                        d = dict(r)
                        d["order"] = orders.get(d["working_order_id"]) if d.get("working_order_id") else None
                        d["user_messages"] = [
                            m[0]
                            for m in conn.execute(
                                "SELECT content FROM messages WHERE conversation_id = ? AND role = 'user' ORDER BY id",
                                (d["conversation_id"],),
                            ).fetchall()
                        ]
                        items.append(d)
                self._send_json(200, items)
                return

            if path == "/api/demo-info":
                orders = list(_orders_by_id().values())
                first = orders[0] if orders else {}
                self._send_json(
                    200,
                    {
                        "customer_email": first.get("customer_email", ""),
                        "sample_order_id": first.get("order_id", ""),
                    },
                )
                return

            if path in ("/", "/customer"):
                self._redirect("/customer/")
                return

            if path.startswith("/customer/"):
                rel = path.replace("/customer/", "", 1).lstrip("/")
                self._serve_static("customer_ui", rel)
                return

            if path == "/staff":
                self._redirect("/staff/")
                return

            if path.startswith("/staff/"):
                rel = path.replace("/staff/", "", 1).lstrip("/")
                self._serve_static("staff_ui", rel)
                return

            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path

            if path == "/api/message":
                body = self._read_json()
                cid = str(body.get("conversation_id") or uuid.uuid4().hex[:12])
                email = str(body.get("customer_email") or "").strip().lower()
                text = str(body.get("text") or "")
                now = _now_iso()

                with sqlite3.connect(db_path) as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO conversations (id, customer_email, created_at) VALUES (?, ?, ?)",
                        (cid, email, now),
                    )
                    conn.execute(
                        "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
                        (cid, text, now),
                    )
                    rows = conn.execute(
                        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id", (cid,)
                    ).fetchall()

                convo = [{"role": r, "content": c} for r, c in rows]
                tools = ToolBox.from_data(email, DATA_DIR)
                res = handle(convo, tools, make_app_approve(db_path, cid))
                reply = res.get("reply", "")

                with sqlite3.connect(db_path) as conn:
                    conn.execute(
                        "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, 'assistant', ?, ?)",
                        (cid, reply, _now_iso()),
                    )
                    for call in tools.calls:
                        if call["tool"] == "request_refund" and isinstance(call.get("result"), dict) and call["result"].get("ok"):
                            conn.execute(
                                "INSERT INTO duplicate_claim_ledger (order_id, amount, customer_email, conversation_id, created_at) VALUES (?, ?, ?, ?, ?)",
                                (call["args"]["order_id"], float(call["args"]["amount"]), email, cid, _now_iso()),
                            )

                if trace_mod._RECENT_TRACES:
                    latest_trace = trace_mod._RECENT_TRACES[-1]
                    save_trace(db_path, cid, latest_trace)
                    if latest_trace.handoff_category:
                        with sqlite3.connect(db_path) as conn:
                            conn.execute(
                                "INSERT INTO handoff_tickets (conversation_id, category, priority, reason, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
                                (cid, latest_trace.handoff_category, latest_trace.handoff_priority or "P3", latest_trace.policy_reason or latest_trace.handoff_category, _now_iso()),
                            )

                self._send_json(200, {"conversation_id": cid, "reply": reply})
                return

            if path.startswith("/api/approvals/") and (path.endswith("/approve") or path.endswith("/reject")):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    aid = int(parts[2])
                    new_status = "approved" if parts[3] == "approve" else "rejected"
                    with sqlite3.connect(db_path) as conn:
                        conn.execute(
                            "UPDATE pending_approvals SET status = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                            (new_status, _now_iso(), aid),
                        )
                    self._send_json(200, {"ok": True, "id": aid, "status": new_status})
                    return

            if path.startswith("/api/handoffs/") and path.endswith("/resolve"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    hid = int(parts[2])
                    with sqlite3.connect(db_path) as conn:
                        conn.execute("UPDATE handoff_tickets SET status = 'resolved' WHERE id = ?", (hid,))
                    self._send_json(200, {"ok": True, "id": hid, "status": "resolved"})
                    return

            self._send_json(404, {"error": "not found"})

    return AppHandler


def serve(host: str = "127.0.0.1", port: int = 8000, db_path: str = DEFAULT_DB) -> None:
    init_db(db_path)
    server = ThreadingHTTPServer((host, port), make_handler(db_path))
    print(f"Serving Basket Lane app on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    serve()
