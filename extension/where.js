// SPDX-License-Identifier: GPL-3.0-only
// Each container has its own localStorage. See spaces.js.
const mark = location.hash.match(/^#mark=([\w-]+)$/)?.[1];
if (mark && top === self) {
  localStorage.setItem("container", mark);
  chrome.runtime.sendMessage({ space: "marked" });
} else {
  chrome.runtime.sendMessage({ space: "here", id: localStorage.getItem("container") ?? "none" })
    .then(answer => parent.postMessage({ reefora: answer }, "*"));
}
