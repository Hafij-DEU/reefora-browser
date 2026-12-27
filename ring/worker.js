// SPDX-License-Identifier: GPL-3.0-only
chrome.runtime.onMessage.addListener(message => {
  chrome.runtime.sendNativeMessage("io.github.astrabrowser.notify", message).catch(() => {});
});
