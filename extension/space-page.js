// SPDX-License-Identifier: GPL-3.0-only
// Is this tab in a container that is locked? Only asked when one has a password.
(async () => {
  const { locks = {} } = await chrome.storage.local.get("locks").catch(() => ({}));
  if (!Object.keys(locks).length) return;
  const root = document.documentElement;
  const show = () => root.style.removeProperty("visibility");
  root.style.setProperty("visibility", "hidden", "important");
  const answer = await chrome.runtime.sendMessage({ space: "page", url: location.href }).catch(() => null);
  if (answer?.locked) return stop();
  if (!answer?.ask) return show();
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;width:1px;height:1px;border:0;visibility:hidden";
  frame.src = chrome.runtime.getURL("where.html");
  const done = open => {
    removeEventListener("message", heard);
    clearTimeout(timer);
    frame.remove();
    open ? show() : stop();
  };
  const heard = e => e.source === frame.contentWindow && e.origin === new URL(frame.src).origin && done(!e.data?.reefora?.locked);
  const timer = setTimeout(done, 4000, true);
  addEventListener("message", heard);
  root.append(frame);
})();
