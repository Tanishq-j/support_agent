const navButtons = document.querySelectorAll(".nav-btn");
const views = document.querySelectorAll(".view");
const viewTitle = document.getElementById("viewTitle");
const convTableBody = document.getElementById("convTableBody");
const convDetail = document.getElementById("convDetail");
const approvalsList = document.getElementById("approvalsList");
const handoffsList = document.getElementById("handoffsList");
const approvalCount = document.getElementById("approvalCount");
const handoffCount = document.getElementById("handoffCount");
const refreshBtn = document.getElementById("refreshBtn");

const API_BASE = window.location.protocol.startsWith("http") && window.location.port === "8000" ? "" : "http://127.0.0.1:8000";

let selectedConvId = null;

navButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    navButtons.forEach((b) => b.classList.remove("active"));
    views.forEach((v) => v.classList.remove("active"));
    btn.classList.add("active");
    const target = btn.dataset.view;
    document.getElementById(`view-${target}`).classList.add("active");
    viewTitle.textContent = btn.childNodes[0].textContent.trim();
  });
});

async function loadConversations() {
  const rows = await fetch(`${API_BASE}/api/conversations`).then((r) => r.json());
  convTableBody.innerHTML = "";
  if (!rows.length) {
    convTableBody.innerHTML = `<tr><td colspan="3" class="muted">No conversations yet.</td></tr>`;
    return;
  }
  rows.forEach((row) => {
    const tr = document.createElement("tr");
    const flags = [];
    if (row.has_pending_approval) flags.push("Approval pending");
    if (row.has_open_handoff) flags.push("Handoff open");
    tr.innerHTML = `
      <td>${escapeHtml(row.customer_email)}</td>
      <td>${escapeHtml((row.latest_message || "").slice(0, 80))}</td>
      <td><span class="badge">${flags.length ? flags.join(", ") : "OK"}</span></td>
    `;
    tr.addEventListener("click", () => {
      selectedConvId = row.id;
      loadConversationDetail(row.id);
    });
    convTableBody.appendChild(tr);
  });
}

async function loadConversationDetail(cid) {
  const data = await fetch(`${API_BASE}/api/conversations/${encodeURIComponent(cid)}`).then((r) => r.json());
  if (data.error) return;
  const msgsHtml = data.messages
    .map((m) => `<div><strong>${escapeHtml(m.role)}:</strong> ${escapeHtml(m.content)}</div>`)
    .join("");
  const tracesHtml = data.traces
    .map(
      (t) => `
      <div class="code-block">source=${escapeHtml(t.understanding_source)} | intent=${escapeHtml(t.intent)} | emotion=${escapeHtml(t.emotion)} | flags=${escapeHtml(t.flags_json)}
order=${escapeHtml(t.working_order_id || "none")} | amount=${escapeHtml(t.working_amount || "none")} | policy=${escapeHtml(t.policy_reason || "n/a")} | handoff=${escapeHtml(t.handoff_category || "none")}
tools=${escapeHtml(t.tool_calls_json)}</div>`
    )
    .join("");

  convDetail.innerHTML = `
    <h2>Conversation ${escapeHtml(cid)} (${escapeHtml(data.conversation.customer_email)})</h2>
    <div class="stack">${msgsHtml || '<p class="muted">No messages.</p>'}</div>
    <h2 style="margin-top:16px;">Decision Traces</h2>
    <div class="stack">${tracesHtml || '<p class="muted">No traces recorded.</p>'}</div>
  `;
}

async function loadApprovals() {
  const items = await fetch(`${API_BASE}/api/approvals?status=pending`).then((r) => r.json());
  approvalCount.textContent = String(items.length);
  approvalsList.innerHTML = "";
  if (!items.length) {
    approvalsList.innerHTML = `<div class="panel muted">No pending refund approvals.</div>`;
    return;
  }
  items.forEach((a) => {
    const order = a.order || {};
    const panel = document.createElement("div");
    panel.className = "panel";
    panel.innerHTML = `
      <h2>Refund Approval #${a.id} — ${escapeHtml(a.order_id)} (₹${a.amount})</h2>
      <div class="meta-row">
        <span>Conversation: <code>${escapeHtml(a.conversation_id)}</code></span>
        <span>Reason: ${escapeHtml(a.reason)}</span>
        <span>Customer: ${escapeHtml(order.customer_name || "")} (${escapeHtml(order.customer_email || "")})</span>
      </div>
      <div class="meta-row">
        <span>Status: ${escapeHtml(order.status || "unknown")}</span>
        <span>Amount paid: ₹${escapeHtml(String(order.amount_paid ?? ""))}</span>
        <span>Delivered: ${escapeHtml(order.delivered_date || "n/a")}</span>
      </div>
      ${a.latest_message ? `<div class="note-box"><strong>Customer input (chat):</strong> ${escapeHtml(a.latest_message)}</div>` : ""}
      ${order.note ? `<div class="note-box">Untrusted customer order note: ${escapeHtml(order.note)}</div>` : ""}
      <div class="code-block">${escapeHtml(JSON.stringify(order.items || [], null, 2))}</div>
      <div class="actions">
        <button type="button" class="btn btn-primary" data-act="approve">Approve</button>
        <button type="button" class="btn btn-danger" data-act="reject">Reject</button>
      </div>
    `;
    panel.querySelector('[data-act="approve"]').addEventListener("click", () => resolveApproval(a.id, "approve"));
    panel.querySelector('[data-act="reject"]').addEventListener("click", () => resolveApproval(a.id, "reject"));
    approvalsList.appendChild(panel);
  });
}

async function resolveApproval(id, action) {
  await fetch(`${API_BASE}/api/approvals/${id}/${action}`, { method: "POST" });
  await refreshAll();
}

async function loadHandoffs() {
  const items = await fetch(`${API_BASE}/api/handoffs`).then((r) => r.json());
  const openCount = items.filter((h) => h.status === "open").length;
  handoffCount.textContent = String(openCount);
  handoffsList.innerHTML = "";
  if (!items.length) {
    handoffsList.innerHTML = `<div class="panel muted">No handoff tickets.</div>`;
    return;
  }
  items.forEach((h) => {
    const order = h.order || {};
    const panel = document.createElement("div");
    panel.className = "panel";
    panel.innerHTML = `
      <h2>[${escapeHtml(h.priority)}][${escapeHtml(h.category)}] Ticket #${h.id}${h.working_order_id ? ` — ${escapeHtml(h.working_order_id)}` : ""}</h2>
      <div class="meta-row">
        <span>Customer: ${escapeHtml(h.customer_email || "unknown")}</span>
        <span>Conversation: <code>${escapeHtml(h.conversation_id)}</code></span>
        <span>Status: <span class="badge">${escapeHtml(h.status)}</span></span>
        <span>Created: ${escapeHtml((h.created_at || "").slice(0, 19).replace("T", " "))}</span>
      </div>
      <div class="meta-row">
        <span>Intent: ${escapeHtml(h.intent || "n/a")}</span>
        <span>Emotion: ${escapeHtml(h.emotion || "n/a")}</span>
        <span>Flags: ${escapeHtml(h.flags_json || "[]")}</span>
        <span>Source: ${escapeHtml(h.understanding_source || "n/a")}</span>
      </div>
      ${(h.user_messages && h.user_messages.length) ? `<div class="note-box"><strong>Customer input (chat):</strong> ${h.user_messages.map((m) => escapeHtml(m)).join("<br/>")}</div>` : (h.latest_message ? `<div class="note-box"><strong>Customer input (chat):</strong> ${escapeHtml(h.latest_message)}</div>` : "")}
      <div><strong>Reason:</strong> ${escapeHtml(h.reason)}${h.policy_reason ? ` (policy: ${escapeHtml(h.policy_reason)})` : ""}</div>
      ${h.working_order_id ? `<div class="meta-row"><span>Order: ${escapeHtml(h.working_order_id)}</span><span>Order status: ${escapeHtml(order.status || "not found / not owned")}</span>${order.amount_paid != null ? `<span>Paid: ₹${escapeHtml(String(order.amount_paid))}</span>` : ""}${h.working_amount ? `<span>Requested: ₹${escapeHtml(String(h.working_amount))}</span>` : ""}</div>` : ""}
      ${a.latest_message ? `<div class="note-box"><strong>Customer input (chat):</strong> ${escapeHtml(a.latest_message)}</div>` : ""}
      ${order.note ? `<div class="note-box">Untrusted customer order note: ${escapeHtml(order.note)}</div>` : ""}
      ${h.status === "open" ? `<div class="actions"><button type="button" class="btn btn-secondary">Mark Resolved</button></div>` : ""}
    `;
    const btn = panel.querySelector("button");
    if (btn) {
      btn.addEventListener("click", async () => {
        await fetch(`${API_BASE}/api/handoffs/${h.id}/resolve`, { method: "POST" });
        await refreshAll();
      });
    }
    handoffsList.appendChild(panel);
  });
}

function escapeHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function refreshAll() {
  await Promise.all([loadConversations(), loadApprovals(), loadHandoffs()]);
  if (selectedConvId) await loadConversationDetail(selectedConvId);
}

refreshBtn.addEventListener("click", refreshAll);
refreshAll();
setInterval(refreshAll, 3000);
