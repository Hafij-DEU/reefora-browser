// SPDX-License-Identifier: GPL-3.0-only
// Private tabs: each is in a temporary container of its own, which the browser
// deletes. The rest is done here: what they visit is taken out of the history
// again, and they are not there any more after the browser was closed.
import { enqueue, engine, openBeside, seen } from "./containers.js";

const local = chrome.storage.local;
const session = chrome.storage.session;
const ids = new Set();
const ready = session.get({ private: [] }).then(s => s.private.forEach(id => ids.add(id)));

export const isPrivate = async id => {
  await ready;
  return ids.has(id);
};
export async function add(id) {
  await ready;
  if (ids.has(id)) return;
  ids.add(id);
  await remember();
  const tab = await chrome.tabs.get(id).catch(() => null);
  if (tab?.url) forget(tab.url);
}

/** A new private tab, the first one from the left. Pinned tabs stay before it. */
export const open = windowId => enqueue(async () => {
  const pinned = await chrome.tabs.query({ windowId, pinned: true });
  await engine(async ask => {
    const { before } = await ask({ target: "temporary" });
    try {
      await add(await openBeside({ windowId, index: pinned.length - 1 }));
    } finally {
      if (before !== "temporary") await ask({ target: before });
    }
  });
});

// History. The start page may change it, if the user has allowed that. A new
// permission here would switch this extension off at an update.

function forget(url) {
  if (/^https?:/.test(url)) chrome.runtime.sendMessage("@START_ID@", { cmd: "forget", url, since: Date.now() - 3000 }).catch(() => {});
}

// After a restart the browser opens these tabs again, with other IDs. They are
// known by their place and a hash of their address.

async function mark(tab) {
  let { privateSalt } = await local.get("privateSalt");
  if (!privateSalt) await local.set({ privateSalt: (privateSalt = crypto.randomUUID()) });
  const text = `${privateSalt} ${tab.index} ${tab.url || tab.pendingUrl}`;
  return btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))));
}
let cleaned = Promise.resolve();
let saving = Promise.resolve();
function remember() {
  saving = saving.then(async () => {
    await cleaned;
    await session.set({ private: [...ids] });
    const tabs = (await chrome.tabs.query({})).filter(t => ids.has(t.id));
    await local.set({ privateTabs: await Promise.all(tabs.map(mark)) });
  }).catch(() => {});
  return saving;
}
export function started() {
  cleaned = (async () => {
    const { privateTabs } = await local.get({ privateTabs: [] });
    if (!privateTabs.length) return;
    const tabs = await chrome.tabs.query({});
    const marks = await Promise.all(tabs.map(mark));
    const old = tabs.filter((t, i) => privateTabs.includes(marks[i]));
    if (old.length && old.length === tabs.length) await chrome.tabs.create({});
    await chrome.tabs.remove(old.map(t => t.id));
    await local.set({ privateTabs: [] });
  })().catch(() => {});
  return cleaned;
}

chrome.tabs.onCreated.addListener(async tab => {
  // A link that a private tab opens is in the same container.
  if (tab.openerTabId !== undefined && !/^chrome:\/\/newtab/.test(tab.pendingUrl ?? tab.url) && (await isPrivate(tab.openerTabId))) add(tab.id);
});
chrome.tabs.onUpdated.addListener(async (id, change) => {
  if (!change.url || !(await isPrivate(id))) return;
  forget(change.url);
  remember();
});
chrome.tabs.onMoved.addListener(() => ids.size && remember());
chrome.tabs.onRemoved.addListener(async (id, { isWindowClosing }) => {
  await ready;
  if (isWindowClosing) return;
  const had = ids.size;
  ids.delete(id);
  if (had) remember();
});
