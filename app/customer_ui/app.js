const chatLog = document.getElementById("chatLog");
const emptyState = document.getElementById("emptyState");
const chatForm = document.getElementById("chatForm");
const msgInput = document.getElementById("msgInput");
const sendBtn = document.getElementById("sendBtn");
const emailInput = document.getElementById("customerEmail");
const newChatBtn = document.getElementById("newChatBtn");

const API_BASE = window.location.protocol.startsWith("http") && window.location.port === "8000" ? "" : "http://127.0.0.1:8000";

let conversationId = "conv-" + Math.random().toString(36).slice(2, 10);

fetch(`${API_BASE}/api/demo-info`)
  .then((r) => (r.ok ? r.json() : null))
  .then((info) => {
    if (!info) return;
    if (info.customer_email) emailInput.value = info.customer_email;
    if (info.sample_order_id && emptyState) {
      const code = emptyState.querySelector("code");
      if (code) code.textContent = `Where is my order ${info.sample_order_id}?`;
    }
  })
  .catch(() => {});

function appendMessage(role, text, isPending = false) {
  if (emptyState) emptyState.style.display = "none";
  const div = document.createElement("div");
  div.className = `msg ${role}${isPending ? " pending" : ""}`;
  const label = document.createElement("span");
  label.className = "msg-role";
  label.textContent = role === "user" ? "You" : "Basket Lane Support";
  const body = document.createElement("div");
  body.textContent = text;
  div.appendChild(label);
  div.appendChild(body);
  chatLog.appendChild(div);
  chatLog.scrollTop = chatLog.scrollHeight;
  return div;
}

newChatBtn.addEventListener("click", () => {
  conversationId = "conv-" + Math.random().toString(36).slice(2, 10);
  chatLog.innerHTML = "";
  chatLog.appendChild(emptyState);
  emptyState.style.display = "block";
});

msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    chatForm.requestSubmit();
  }
});

chatForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = msgInput.value.trim();
  const email = emailInput.value.trim();
  if (!text || !email) return;

  appendMessage("user", text);
  msgInput.value = "";
  sendBtn.disabled = true;

  const waitBubble = appendMessage(
    "assistant",
    "Checking your request (if a refund requires manager approval, waiting for staff response)...",
    true
  );

  try {
    const resp = await fetch(`${API_BASE}/api/message`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        conversation_id: conversationId,
        customer_email: email,
        text,
      }),
    });
    const data = await resp.json();
    waitBubble.remove();
    appendMessage("assistant", data.reply || "No reply returned.");
  } catch (err) {
    waitBubble.remove();
    appendMessage("assistant", "Error contacting support server: " + err.message);
  } finally {
    sendBtn.disabled = false;
    msgInput.focus();
  }
});
