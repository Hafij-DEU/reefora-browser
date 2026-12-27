// SPDX-License-Identifier: GPL-3.0-only
// A website needs two things to notify: leave to show notifications, and
// Reefora's helper for when Reefora is closed. One question turns on both. It comes
// on websites added on the Notifications page, on those that already have leave,
// and on WhatsApp.
(async () => {
  const { origin, host } = location;
  let card = null;
  let wanted = false;
  let enabling = null;
  const turnOn = () => (enabling ??= enable());

  async function enable() {
    const reply = await chrome.runtime.sendMessage({ notifyHere: true }).catch(() => null);
    if (reply?.ok) return; // The page loads again.
    card?.close();
    card = astraCard("Only while Reefora is open", reply?.error ?? "Reefora's helper did not answer.", []);
  }

  async function look() {
    const { notify, notifyAdd, notifyNo } = await chrome.storage.local.get({ notify: [], notifyAdd: [], notifyNo: [] });
    const permission = Notification.permission;
    const added = notifyAdd.includes(origin);
    if (notify.includes(origin) && permission !== "default") return;
    if (added && permission === "granted") return turnOn();
    if (!added && (notifyNo.includes(origin) || permission === "denied")) return;
    if (!added && permission === "default" && !notify.includes(origin) && host !== "web.whatsapp.com") return;
    card?.close();
    if (permission === "denied") {
      card = astraCard(`${host} may not notify you`, "Click the icon left of the address, allow notifications, and load the page again.", [
        ["Close", "", card => card.close()],
      ]);
      return;
    }
    card = astraCard("Notify you about this website?", `${host} can show messages on your desktop, also while Reefora is closed.`, [
      ["Not now", "", card => (chrome.runtime.sendMessage({ notifyNo: true }), card.close())],
      ["Turn on", "main", async card => {
        wanted = true;
        card.say("Notify you about this website?", "Now choose Allow at the top of the window.");
        if ((await Notification.requestPermission()) === "granted") turnOn();
        else card.say("Notifications are off", "To allow them, click the icon left of the address.", 6000);
      }],
    ]);
  }

  await look();
  const status = await navigator.permissions.query({ name: "notifications" });
  // Also when leave was given in the browser's settings.
  status.onchange = () => (!wanted ? look() : status.state === "granted" && turnOn());
})();
