/* app.js — Client-side logic for the Publication Agent web UI.
 *
 * Manages sessions, streams SSE events from the Flask backend, renders
 * chat bubbles and tool-call progress lines, and refreshes the live
 * preview iframe when the agent produces HTML.
 */

// ── DOM references ────────────────────────────────────────────────────────
const btnNew = document.getElementById("btn-new");
const btnSend = document.getElementById("btn-send");
const userInput = document.getElementById("user-input");
const messageList = document.getElementById("message-list");
const previewPlaceholder = document.getElementById("preview-placeholder");
const previewIframe = document.getElementById("preview-iframe");
const openFull = document.getElementById("open-full");

// ── State ─────────────────────────────────────────────────────────────────
let sessionId = null;
let eventSource = null;
let isGenerating = false;

// ── Helpers ───────────────────────────────────────────────────────────────

function scrollToBottom() {
  messageList.scrollTop = messageList.scrollHeight;
}

function removeSpinner() {
  const spinner = document.getElementById("current-spinner");
  if (spinner) spinner.remove();
}

function appendSpinner(label) {
  removeSpinner();
  const el = document.createElement("div");
  el.className = "spinner";
  el.id = "current-spinner";
  el.innerHTML =
    '<div class="spinner-dots"><span></span><span></span><span></span></div>' +
    "<span>" + label + "</span>";
  messageList.appendChild(el);
  scrollToBottom();
}

function appendToolLine(text, variant) {
  removeSpinner();
  const line = document.createElement("div");
  line.className = "tool-line" + (variant ? " " + variant : "");
  line.textContent = text;
  messageList.appendChild(line);
  scrollToBottom();
}

function setInputEnabled(enabled) {
  userInput.disabled = !enabled;
  btnSend.disabled = !enabled;
}

// ── Session management ────────────────────────────────────────────────────

async function createSession() {
  try {
    const resp = await fetch("/api/sessions", { method: "POST" });
    const data = await resp.json();
    sessionId = data.session_id;
    messageList.innerHTML = "";
    previewIframe.style.display = "none";
    previewIframe.removeAttribute("src");
    previewPlaceholder.style.display = "";
    openFull.href = "#";
    setInputEnabled(true);
    userInput.focus();
  } catch (err) {
    console.error("Failed to create session:", err);
  }
}

function abortGeneration() {
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  removeSpinner();
  isGenerating = false;
}

// ── SSE event handling ────────────────────────────────────────────────────

function phaseLabel(phase) {
  if (phase === "review") return "Reviewing";
  return "Drafting";
}

function connectSSE(message) {
  const url =
    "/api/sessions/" +
    sessionId +
    "/chat?message=" +
    encodeURIComponent(message);

  eventSource = new EventSource(url);

  eventSource.addEventListener("thinking", function (e) {
    const data = JSON.parse(e.data);
    appendSpinner(phaseLabel(data.phase) + "...");
  });

  eventSource.addEventListener("tool_call", function (e) {
    const data = JSON.parse(e.data);
    appendToolLine(data.label);
    appendSpinner(phaseLabel("draft") + "...");
  });

  eventSource.addEventListener("review_start", function () {
    appendToolLine("Starting review pass...", "review");
    appendSpinner("Reviewing...");
  });

  eventSource.addEventListener("post_process", function (e) {
    const data = JSON.parse(e.data);
    appendToolLine(data.message, "embed");
    appendSpinner("Finalizing...");
  });

  eventSource.addEventListener("html_ready", function () {
    previewPlaceholder.style.display = "none";
    previewIframe.style.display = "";
    const previewUrl =
      "/api/sessions/" + sessionId + "/preview?t=" + Date.now();
    previewIframe.src = previewUrl;
    openFull.href = "/api/sessions/" + sessionId + "/preview";
  });

  eventSource.addEventListener("warn", function (e) {
    const data = JSON.parse(e.data);
    appendToolLine(data.message, "warn");
    appendSpinner("Working...");
  });

  eventSource.addEventListener("done", function () {
    removeSpinner();
    const bubble = document.createElement("div");
    bubble.className = "bubble bubble-agent";
    bubble.textContent = "Publication ready!";
    messageList.appendChild(bubble);
    scrollToBottom();
    eventSource.close();
    eventSource = null;
    isGenerating = false;
    setInputEnabled(true);
    userInput.focus();
  });

  eventSource.addEventListener("error", function (e) {
    removeSpinner();
    let msg = "Something went wrong. Please try again.";
    // SSE error events with data come from our backend
    if (e.data) {
      try {
        msg = JSON.parse(e.data).message || msg;
      } catch (_) {
        /* ignore parse errors */
      }
    }
    appendToolLine(msg, "warn");
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    isGenerating = false;
    setInputEnabled(true);
  });

  // Built-in EventSource error (connection lost)
  eventSource.onerror = function () {
    // Only act if we haven't already handled a named error event
    if (!isGenerating) return;
    removeSpinner();
    appendToolLine("Connection lost. Please try again.", "warn");
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    isGenerating = false;
    setInputEnabled(true);
  };
}

// ── Send message ──────────────────────────────────────────────────────────

function sendMessage() {
  const text = userInput.value.trim();
  if (!text || !sessionId || isGenerating) return;

  isGenerating = true;
  setInputEnabled(false);

  // User bubble
  const bubble = document.createElement("div");
  bubble.className = "bubble bubble-user";
  bubble.textContent = text;
  messageList.appendChild(bubble);

  userInput.value = "";
  appendSpinner("Starting...");
  connectSSE(text);
}

// ── Init ──────────────────────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", function () {
  createSession();

  btnNew.addEventListener("click", function () {
    abortGeneration();
    createSession();
  });

  btnSend.addEventListener("click", sendMessage);

  userInput.addEventListener("keydown", function (e) {
    if (e.ctrlKey && e.key === "Enter" && !isGenerating && sessionId) {
      e.preventDefault();
      sendMessage();
    }
  });
});
