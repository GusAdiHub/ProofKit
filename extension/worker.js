chrome.action.onClicked.addListener(async (tab) => {
  const base = chrome.runtime.getURL("panel.html");
  const panel = (await chrome.runtime.getContexts({ contextTypes: ["TAB"] }))
    .find((context) => context.documentUrl.startsWith(base));
  if (panel) {
    const accepted = await chrome.runtime.sendMessage({ activate: tab.id }).catch(() => false);
    if (!accepted) await chrome.tabs.update(panel.tabId, { active: true });
    return;
  }
  await chrome.tabs.create({ url: base + "#" + tab.id, windowId: tab.windowId });
});
