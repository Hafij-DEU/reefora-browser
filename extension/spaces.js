// SPDX-License-Identifier: GPL-3.0-only
// Containers as profiles: each can have a window of its own, which comes back
// with its tabs, and a password.
//
// The browser does not tell extensions which container a tab is in. But each
// container has its own localStorage. So a container with a password gets a mark
// there, and where.html, in a hidden frame, reads it in each new tab.
//
// local: locks { id: { salt, hash, rounds, fails, until } }, spaceTabs { id: [url] }, askStart
// session: unlocked [id], where { tab: id }, windows { id: window }, base (target of other windows)
import { engine, enqueue, openBeside, seen, settled } from "./containers.js";

const local = chrome.storage.local;
const session = chrome.storage.session;
const LOCK = chrome.runtime.getURL("lock.html");
const helper = request => chrome.runtime.sendNativeMessage("io.github.astrabrowser.notify", request);
const get = async (area, key, empty) => (await area.get({ [key]: empty }))[key];
let changing = Promise.resolve();
/** Changes one after the other, so that none is lost. */
const change = (area, key, empty, edit) => (changing = changing.catch(() => {}).then(async () => {
  const value = await get(area, key, empty);
  await area.set({ [key]: edit(value) ?? value });
}));

// Password. It keeps others from opening the websites here. The files are not encrypted.

const bytes = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
const base64 = buffer => btoa(String.fromCharCode(...new Uint8Array(buffer)));
async function hash(secret, salt, rounds) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), "PBKDF2", false, ["deriveBits"]);
  return base64(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: rounds }, key, 256));
}
async function check(id, secret) {
  const lock = (await get(local, "locks", {}))[id];
  if (!lock) return null;
  const wait = Math.min(lock.until - Date.now(), 900000);
  if (wait > 0) return `Too many tries. Wait ${Math.ceil(wait / 1000)} seconds.`;
  const right = (await hash(String(secret), bytes(lock.salt), lock.rounds)) === lock.hash;
  await change(local, "locks", {}, locks => {
    if (!locks[id]) return;
    locks[id].fails = right ? 0 : lock.fails + 1;
    if (locks[id].fails >= 5) locks[id].until = Date.now() + 30000 * 2 ** Math.min(locks[id].fails - 5, 5);
  });
  return right ? null : "That is not right.";
}
export async function unlock(id, secret) {
  const error = await check(id, secret);
  if (error) return { ok: false, error };
  await change(session, "unlocked", [], list => [...new Set([...list, id])]);
  return { ok: true };
}
export async function setLock({ id, current, next }) {
  if (!(await seen()).list.some(c => c.id === id)) return { ok: false, error: "This container is not there any more." };
  const error = await check(id, current);
  if (error) return { ok: false, error };
  if (next && next.length < 4) return { ok: false, error: "Use at least 4 characters." };
  if (next) {
    await mark(id);
    const salt = crypto.getRandomValues(new Uint8Array(16));
    const lock = { salt: base64(salt), rounds: 600000, hash: await hash(next, salt, 600000), fails: 0, until: 0 };
    await change(local, "locks", {}, locks => void (locks[id] = lock));
    await change(session, "unlocked", [], list => [...new Set([...list, id])]);
  } else {
    await change(local, "locks", {}, locks => void delete locks[id]);
  }
  await tell();
  return { ok: true };
}
const isLocked = async id => id in (await get(local, "locks", {})) && !(await get(session, "unlocked", [])).includes(id);

/** Opens a page in the container for a moment, which writes the mark there. */
const mark = id => enqueue(() => engine(async ask => {
  const [at] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  const { before } = await ask({ target: id });
  let tab;
  try {
    const done = new Promise((resolve, reject) => {
      marked = resolve;
      setTimeout(reject, 8000, new Error("The container did not answer."));
    });
    tab = await openBeside(at, `${chrome.runtime.getURL("where.html")}#mark=${id}`);
    await done;
  } finally {
    if (before !== id) await ask({ target: before });
    if (tab) await chrome.tabs.remove(tab).catch(() => {});
    await chrome.tabs.update(at.id, { active: true }).catch(() => {});
  }
}));
let marked = () => {};

/** Messages of the pages of this extension and of page.js. */
export async function message({ space, id, secret, url }, tab) {
  if (space === "marked") return void marked();
  if (space === "unlock") return unlock(id, secret);
  if (space === "name") return (await seen()).list.find(c => c.id === id) ?? null;
  if (!tab) return null;
  if (space === "here") await change(session, "where", {}, all => void (all[tab.id] = id));
  const known = (await get(session, "where", {}))[tab.id];
  if (known === undefined) return { ask: true };
  if (!(await isLocked(known))) return { open: true };
  const now = await chrome.tabs.get(tab.id);
  const page = [url, now.pendingUrl, now.url].find(u => /^https?:/.test(u));
  if (page) await chrome.tabs.update(tab.id, { url: `${LOCK}#${known}|${page}` });
  return { locked: true };
}
chrome.tabs.onRemoved.addListener(id => change(session, "where", {}, all => void delete all[id]));

// Windows

const address = t => {
  const url = t.pendingUrl || t.url || "";
  return url.startsWith(LOCK) ? url.slice(url.indexOf("|") + 1) : url;
};
const spaceOf = async window => Object.entries(await get(session, "windows", {})).find(([, w]) => w === window)?.[0];

let timer = 0;
function remember() {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    for (const [id, windowId] of Object.entries(await get(session, "windows", {}))) {
      const tabs = await chrome.tabs.query({ windowId }).catch(() => []);
      const urls = tabs.map(address).filter(u => /^https?:/.test(u));
      if (tabs.length) await change(local, "spaceTabs", {}, all => void (all[id] = urls));
    }
  }, 600);
}
chrome.tabs.onUpdated.addListener((_, c) => c.url && remember());
chrome.tabs.onAttached.addListener(remember);
chrome.tabs.onMoved.addListener(remember);
chrome.tabs.onRemoved.addListener((_, { isWindowClosing }) => isWindowClosing || remember());
chrome.windows.onRemoved.addListener(id => {
  clearTimeout(timer); // Its tabs stay remembered.
  change(session, "windows", {}, all => {
    for (const [space, w] of Object.entries(all)) if (w === id) delete all[space];
  });
});

const front = id => chrome.windows.update(id, { focused: true, state: "maximized" });

/** Shows the window of a container, or opens it with the tabs it had. */
export async function open(id) {
  const windows = await get(session, "windows", {});
  if (id === "none") {
    const others = (await chrome.windows.getAll({ windowTypes: ["normal"] })).filter(w => !w.incognito && !Object.values(windows).includes(w.id));
    if (others.length) return front(others[0].id);
  } else if (windows[id]) {
    return front(windows[id]);
  }
  const urls = (await get(local, "spaceTabs", {}))[id] ?? [];
  const at = await chrome.windows.getLastFocused();
  if (!(await spaceOf(at.id))) await session.set({ base: (await seen()).target });
  await enqueue(async () => {
    await engine(ask => ask({ target: id }));
    const window = await chrome.windows.create({ focused: true, state: "maximized" });
    if (id !== "none") await change(session, "windows", {}, all => void (all[id] = window.id));
    const [first] = window.tabs;
    if (id === "none") return;
    let last = first;
    for (const [i, url] of urls.slice(0, 40).entries()) {
      if (i === 0) await chrome.tabs.update(first.id, { url });
      else last = await chrome.tabs.get(await openBeside(last, url));
    }
    if (urls.length > 1) await chrome.tabs.update(first.id, { active: true });
    await front(window.id);
  });
}

/** New tabs open in the container of the window that is in front. */
chrome.windows.onFocusChanged.addListener(async id => {
  if (id === chrome.windows.WINDOW_ID_NONE || !Object.keys(await get(session, "windows", {})).length) return;
  await settled();
  const now = await chrome.windows.getLastFocused().catch(() => null);
  if (!now?.focused || now.id !== id || now.type !== "normal" || now.incognito || now.state === "minimized") return;
  const { target, list } = await seen();
  const space = await spaceOf(id);
  const spaces = Object.keys(await get(session, "windows", {}));
  if (!space && !spaces.includes(target)) return void session.set({ base: target });
  const wanted = space ?? (await get(session, "base", "none"));
  if (wanted === target || (space && !list.some(c => c.id === space))) return;
  if (space && !spaces.includes(target)) await session.set({ base: target });
  await enqueue(() => engine(ask => ask({ target: wanted })));
});
export const inSpace = async tab => (tab ? spaceOf(tab.windowId) : undefined);

// Start

/** The window that asks at the start knows the containers from a file. */
export async function tell() {
  const { list } = await seen();
  const locks = await get(local, "locks", {});
  const ask = await get(local, "askStart", true);
  const color = c => "#" + (c & 0xffffff).toString(16).padStart(6, "0");
  const containers = list.map(c => ({ id: c.id, name: c.name, color: color(c.color), locked: c.id in locks }));
  if (list.length) await helper({ cmd: "container-list", ask, list: containers });
}
chrome.storage.onChanged.addListener((all, area) => area === "local" && (all.containers || all.askStart) && tell().catch(() => {}));
export const state = async () => ({
  askStart: await get(local, "askStart", true), locks: Object.keys(await get(local, "locks", {})),
});

/** The browser has opened its windows again. Finds those of containers. */
let ready = Promise.resolve();
export function started() {
  ready = (async () => {
    await new Promise(done => setTimeout(done, 1200));
    const saved = Object.entries(await get(local, "spaceTabs", {})).filter(([, urls]) => urls.length);
    const windows = await chrome.windows.getAll({ populate: true, windowTypes: ["normal"] });
    const found = {};
    for (const [id, urls] of saved) {
      const same = windows.find(w => {
        const open = w.tabs.map(address).filter(u => /^https?:/.test(u));
        return !Object.values(found).includes(w.id) && open.length === urls.length && urls.every(u => open.includes(u));
      });
      if (same) found[id] = same.id;
    }
    await session.set({ windows: found });
  })().catch(() => {});
  return ready;
}
/** Chosen in the window at the start. Other windows wait in the dock. */
export async function pick(id, tab) {
  await new Promise(done => setTimeout(done, 300));
  await ready;
  if (!(await seen()).list.some(c => c.id === id)) return chrome.tabs.remove(tab.id);
  const before = await chrome.windows.getAll({ windowTypes: ["normal"] });
  await open(id);
  const own = (await get(session, "windows", {}))[id];
  const alone = (await chrome.tabs.query({ windowId: tab.windowId })).length === 1;
  await (alone ? chrome.tabs.update(tab.id, { url: "chrome://newtab/" }) : chrome.tabs.remove(tab.id));
  for (const w of before) if (w.id !== own) await chrome.windows.update(w.id, { state: "minimized" }).catch(() => {});
  await front(own);
}
