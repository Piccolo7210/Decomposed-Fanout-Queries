// popup.js — handles the extension toolbar popup settings panel
(async () => {
  const urlInput   = document.getElementById("backend-url");
  const modelInput = document.getElementById("model-name");
  const saveBtn    = document.getElementById("save-btn");
  const statusBar  = document.getElementById("status-bar");

  // Load saved values
  const stored = await chrome.storage.sync.get(["backendUrl", "modelName"]);
  if (stored.backendUrl) urlInput.value   = stored.backendUrl;
  if (stored.modelName)  modelInput.value = stored.modelName;

  saveBtn.addEventListener("click", async () => {
    await chrome.storage.sync.set({
      backendUrl: urlInput.value.trim(),
      modelName:  modelInput.value.trim(),
    });
    statusBar.style.display = "block";
    setTimeout(() => { statusBar.style.display = "none"; }, 2000);
  });
})();