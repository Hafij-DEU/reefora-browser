// SPDX-License-Identifier: GPL-3.0-only
// Adds the website that the user saves to the sites of the start page.
importScripts("defaults.js");

async function site({ action, url, name }) {
  const { start } = await chrome.storage.local.get("start");
  const sites = start?.sites ?? DEFAULTS.sites;
  const has = sites.some(s => s.url === url);
  if (action === "has") return { ok: true, has };
  if (!/^https?:/.test(url)) return { ok: false, error: "Only websites can be saved." };
  const changed = action === "add" ? (has ? sites : [...sites, { name, url }]) : sites.filter(s => s.url !== url);
  if (changed !== sites) await chrome.storage.local.set({ start: { ...DEFAULTS, ...start, sites: changed } });
  return { ok: true };
}

/** Takes the visits of a private tab out of the history. A visit is known by its
 * time, so that others of the same address stay. */
async function forget({ url, since }) {
  if (!chrome.history) return; // Not allowed
  for (const ms of [200, 1500, 5000]) {
    await new Promise(done => setTimeout(done, ms));
    const visits = await chrome.history.getVisits({ url }).catch(() => []);
    for (const { visitTime } of visits.filter(v => v.visitTime >= since)) {
      await chrome.history.deleteRange({ startTime: visitTime - 1, endTime: visitTime + 1 });
    }
  }
}

chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
  if (sender.id !== "@ASTRA_ID@") return false;
  // The built-in extension knows when Reefora is new here.
  if (message?.cmd === "welcome") chrome.tabs.create({ url: "welcome.html" });
  if (message?.cmd === "forget") forget(message);
  if (message?.cmd !== "site") return false;
  site(message).then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
  return true;
});
