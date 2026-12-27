// SPDX-License-Identifier: GPL-3.0-only
// Containers: websites with their own cookies and a colour on the tab. The
// browser has them, but offers extensions nothing for it. Only its settings page
// can change where new tabs open, so a settings tab in the background is asked
// for a moment (see "containers" in scripts/build.py).
//
// target: "none", "temporary" or the ID of a container.
// Kept in storage: containers { list, target } as last seen, and
// containerWish { start, links }: for the next start, and for links from other
// programs ("current" is where new tabs open).

const local = chrome.storage.local;
const asking = new Set();

export const wish = async () => ({ start: "none", links: "none", ...(await local.get("containerWish")).containerWish });
export const seen = async () => (await local.get({ containers: { list: [], target: "none" } })).containers;

const address = (n, request) => `chrome://settings/#reefora=${encodeURIComponent(JSON.stringify({ n, ...request }))}`;

/** One at a time, because each may change where new tabs open for a moment. */
let queue = Promise.resolve();
export function enqueue(work) {
  const done = queue.then(work);
  queue = done.catch(() => {});
  return done;
}
export const settled = () => queue;

/** Runs work(ask) while the settings tab is there. ask({ target }) changes where
 * new tabs open; without target it only tells. */
export async function engine(work) {
  const waiting = new Map();
  const heard = (id, change) => {
    const [, n, json] = (id === tab?.id && change.title?.match(/^reefora:(\d+):(.*)$/s)) || [];
    if (json) waiting.get(n)?.(JSON.parse(json));
  };
  let tab;
  let n = 0;
  chrome.tabs.onUpdated.addListener(heard);
  const ask = async request => {
    const answer = new Promise((resolve, reject) => {
      waiting.set(String(++n), resolve);
      setTimeout(reject, 8000, new Error("The browser did not answer about containers."));
    });
    const url = address(n, request);
    if (tab) {
      await chrome.tabs.update(tab.id, { url });
    } else {
      tab = await chrome.tabs.create({ url, active: false });
      asking.add(tab.id);
    }
    const state = await answer;
    if (state.error) throw new Error(state.error);
    await local.set({ containers: { list: state.list, target: state.target } });
    return state;
  };
  try {
    return await work(ask);
  } finally {
    chrome.tabs.onUpdated.removeListener(heard);
    if (tab) await chrome.tabs.remove(tab.id).catch(() => {});
  }
}

export const refresh = () => enqueue(() => engine(ask => ask({})));
export const setTarget = target => enqueue(() => engine(ask => ask({ target })));

/** A new tab, which opens where new tabs open, moved next to the tab "at". */
export async function openBeside(at, url) {
  const window = await chrome.windows.create({ state: "minimized" });
  const [fresh] = window.tabs;
  await chrome.tabs.move(fresh.id, { windowId: at.windowId, index: at.index + 1 });
  await chrome.tabs.update(fresh.id, { ...(url && { url }), active: true });
  return fresh.id;
}

/** New tabs open in target from now on, and so does the start page in "at". */
export const switchTo = (target, at) => enqueue(async () => {
  await engine(ask => ask({ target }));
  await openBeside(at);
  await chrome.tabs.remove(at.id);
});

/** A link from another program. "at" is the tab that the start script opened. */
export const openLink = (url, at) => enqueue(async () => {
  const { links } = await wish();
  const temporary = links === "temporary" || (links === "current" && (await seen()).target === "temporary");
  let id;
  try {
    if (links === "current") {
      id = await openBeside(at, url);
    } else if (links === "none") {
      return chrome.tabs.update(at.id, { url });
    } else {
      await engine(async ask => {
        const { before } = await ask({ target: links });
        try {
          id = await openBeside(at, url);
        } finally {
          if (before !== links) await ask({ target: before });
        }
      });
    }
  } catch (e) {
    // Better without a container than not at all.
    console.warn("Reefora:", e);
    return chrome.tabs.update(at.id, { url });
  }
  if (temporary) opened(id);
  await chrome.tabs.remove(at.id);
  // While the browser starts, it brings the last session's tab to the front.
  for (const ms of Date.now() - startedAt < 15000 ? [0, 700, 1500] : [0]) {
    if (ms) await new Promise(done => setTimeout(done, ms));
    await chrome.tabs.update(id, { active: true }).catch(() => {});
  }
});
let opened = () => {};
export const onTemporary = listener => (opened = listener);

/** At the start of the browser, the start script has set the target already. */
let startedAt = 0;
export async function started() {
  startedAt = Date.now();
  // The browser was closed while one of these was open.
  chrome.tabs.query({}).then(tabs => {
    const left = tabs.filter(t => !asking.has(t.id) && (t.url || t.pendingUrl)?.startsWith("chrome://settings/#reefora="));
    return chrome.tabs.remove(left.map(t => t.id));
  });
  const { start } = await wish();
  const { list } = await seen();
  await local.set({ containers: { list, target: start } });
}

// The user can also change containers on the settings page.
const settingsTabs = new Set();
chrome.tabs.onUpdated.addListener((id, change) => {
  if (change.url && !asking.has(id)) settingsTabs[change.url.startsWith("chrome://settings") ? "add" : "delete"](id);
});
chrome.tabs.onRemoved.addListener((id, { isWindowClosing }) => {
  if (asking.delete(id)) return;
  if (settingsTabs.delete(id) && !isWindowClosing) refresh().catch(() => {});
});
