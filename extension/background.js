chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason !== "install") return;
  console.log("[FanOut] Extension installed. Open ChatGPT to start.");
  try {
    chrome.storage.sync.set({
      backendUrl: "http://localhost:8000/decompose",
      modelName:  "llama3.2:3b",
    }, () => {
      if (chrome.runtime.lastError) {
        console.error("[FanOut] storage.sync.set failed:", chrome.runtime.lastError.message);
      }
    });
  } catch (e) {
    console.error("[FanOut] storage unavailable:", e);
  }
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === "FANOUT_RESULT") {
    chrome.runtime.sendMessage(message).catch(() => {});
  }
  sendResponse({ ok: true });
  return true;
});