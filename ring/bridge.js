// SPDX-License-Identifier: GPL-3.0-only
// Between WhatsApp's page and Reefora's service: notifications, and whether the
// user is signed in.
(() => {
  const send = message => chrome.runtime.sendMessage(message).catch(() => {});
  document.addEventListener("astra-ring", e => send(JSON.parse(e.detail)));

  let told = null;
  let outs = 0;
  setInterval(() => {
    const inside = document.querySelector("#pane-side, #side") !== null;
    outs = !inside && (location.pathname.startsWith("/login") || document.querySelector("canvas")) ? outs + 1 : 0;
    const now = inside ? "in" : outs >= 10 ? "out" : told;
    if (now === told) return;
    told = now;
    send({ cmd: "ring-state", signedIn: now === "in" });
    if (now === "in" && !sessionStorage.getItem("astraHidden")) {
      astraCard("WhatsApp is connected", "You can close this window. From now on calls ring here also while Reefora is closed.", [["OK", "main", card => card.close()]]);
    }
  }, 3000);
})();
