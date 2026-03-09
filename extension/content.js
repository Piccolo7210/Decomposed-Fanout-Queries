// content.js — injected into ChatGPT pages
(function () {
  "use strict";

  const BACKEND_URL = "http://localhost:8000/decompose";
  const SIDEBAR_ID  = "fanout-sidebar";

  let lastSessionData = null;

  function createSidebar() {
    if (document.getElementById(SIDEBAR_ID)) return;
    const sidebar = document.createElement("div");
    sidebar.id = SIDEBAR_ID;
    sidebar.innerHTML = `
      <div class="fanout-header">
        <span class="fanout-title">⚡ Fan-Out Queries</span>
        <button class="fanout-close" title="Close">✕</button>
      </div>
      <div class="fanout-status" id="fanout-status">Waiting for a prompt…</div>
      <div class="fanout-list"  id="fanout-list"></div>
      <div class="fanout-footer" id="fanout-footer" style="display:none">
        <button class="fanout-dl-btn" id="fanout-dl-btn">⬇ Download JSON</button>
      </div>
    `;
    document.body.appendChild(sidebar);
    sidebar.querySelector(".fanout-close").addEventListener("click", () =>
      sidebar.classList.toggle("fanout-hidden")
    );
    document.getElementById("fanout-dl-btn").addEventListener("click", downloadJSON);
  }

  function setStatus(msg) {
    const el = document.getElementById("fanout-status");
    if (el) el.textContent = msg;
  }

  function renderSubqueries(records) {
    const list   = document.getElementById("fanout-list");
    const footer = document.getElementById("fanout-footer");
    if (!list) return;
    list.innerHTML = "";

    records.forEach((rec, i) => {
      const card = document.createElement("div");
      card.className = "fanout-card";
      card.innerHTML = `
        <div class="fanout-card-index">${i + 1}</div>
        <div class="fanout-card-body">
          <div class="fanout-tool-badge">${escapeHtml(rec.tool_name)}</div>
          <div class="fanout-query-text">${escapeHtml(rec.sub_query)}</div>
        </div>
      `;
      list.appendChild(card);
    });

    setStatus("");
    if (footer) footer.style.display = "block";
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function downloadJSON() {
    if (!lastSessionData) return;
    const blob = new Blob([JSON.stringify(lastSessionData, null, 2)], { type: "application/json" });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement("a");
    a.href     = url;
    a.download = `fanout_${lastSessionData.session_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function decomposeQuery(prompt) {
    setStatus("🔄 Decomposing query…");
    const list = document.getElementById("fanout-list");
    if (list) list.innerHTML = "";
    const footer = document.getElementById("fanout-footer");
    if (footer) footer.style.display = "none";
    lastSessionData = null;

    try {
      const response = await fetch(BACKEND_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: prompt }),
      });

      if (!response.ok) {
        setStatus(`❌ Backend error (${response.status})`);
        return;
      }

      const data = await response.json();

      let records = [];
      if (data.sub_query_records && data.sub_query_records.length > 0) {
        records = data.sub_query_records.map(r => ({
          tool_name: r.tool_name,
          sub_query: r.extracted_query,
        }));
      } else if (data.subqueries) {
        records = data.subqueries.map(q => ({ tool_name: "unknown", sub_query: q }));
      }

      if (records.length === 0) {
        setStatus("⚠️ No subqueries returned.");
        return;
      }

      lastSessionData = {
        session_id:    data.session_id || "n/a",
        original_query: prompt,
        model_used:    data.model_used || "n/a",
        total_sub_queries: records.length,
        sub_queries:   records,
      };

      renderSubqueries(records);
    } catch (err) {
      console.error("[FanOut]", err);
      setStatus("❌ Could not reach backend. Is it running on port 8000?");
    }
  }

  let lastSeenPrompt = "";

  function extractLatestUserPrompt() {
    const userTurns = document.querySelectorAll('[data-message-author-role="user"]');
    if (!userTurns.length) return null;
    const last  = userTurns[userTurns.length - 1];
    const textEl = last.querySelector(".whitespace-pre-wrap") || last;
    return textEl.innerText.trim();
  }

  function handleNewUserMessage() {
    const prompt = extractLatestUserPrompt();
    if (!prompt || prompt === lastSeenPrompt) return;
    lastSeenPrompt = prompt;
    const sidebar = document.getElementById(SIDEBAR_ID);
    if (sidebar) sidebar.classList.remove("fanout-hidden");
    decomposeQuery(prompt);
  }

  function setupMutationObserver() {
    new MutationObserver((mutations) => {
      for (const m of mutations)
        for (const node of m.addedNodes)
          if (node instanceof HTMLElement &&
              (node.matches('[data-message-author-role="user"]') ||
               node.querySelector('[data-message-author-role="user"]'))) {
            handleNewUserMessage(); return;
          }
    }).observe(document.body, { childList: true, subtree: true });
  }

  function setupSendButtonListener() {
    document.addEventListener("click", (e) => {
      if (e.target.closest('[data-testid="send-button"], button[aria-label*="Send"]'))
        setTimeout(handleNewUserMessage, 600);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        const a = document.activeElement;
        if (a && (a.getAttribute("contenteditable") === "true" || a.tagName === "TEXTAREA"))
          setTimeout(handleNewUserMessage, 600);
      }
    });
  }

  function init() {
    createSidebar();
    setupMutationObserver();
    setupSendButtonListener();
    console.log("[FanOut] Initialized.");
  }

  document.readyState === "loading"
    ? document.addEventListener("DOMContentLoaded", init)
    : init();
})();