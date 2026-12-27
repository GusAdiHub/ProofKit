const button = document.getElementById("continue");
const status = document.getElementById("status");

button.addEventListener("click", async () => {
  button.disabled = true;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const accepted = tab && await chrome.runtime.sendMessage({
      permissionToken: location.hash.slice(1),
      tabId: tab.id,
    });
    if (accepted) {
      window.close();
      return;
    }
  } catch {
    // The panel might already have stopped waiting.
  }
  status.textContent = "Belum bisa lanjut. Periksa tab target dan status di panel ProofKit.";
  button.disabled = false;
});
