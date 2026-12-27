// SPDX-License-Identifier: GPL-3.0-only
// The part of Reefora that has no window.

import * as containers from "./containers.js";
import * as privateTabs from "./private.js";
import * as spaces from "./spaces.js";

const SHIELDS = "blockjmkbacgjkknlgpkjjiijinjdanf";
const START = "@START_ID@";
const HELPER = "io.github.astrabrowser.notify";
const KEEP_VIDEOS = 400;

const helper = request => chrome.runtime.sendNativeMessage(HELPER, request);
const local = chrome.storage.local;
const page = url => {
  try {
    const u = new URL(url);
    return /^https?:$/.test(u.protocol) ? u : null;
  } catch {
    return null;
  }
};

// Dark pages. dark: { all: boolean, sites: { host: boolean } }

const getDark = async () => (await local.get({ dark: { all: false, sites: {} } })).dark;
const isDark = (dark, host) => dark.sites[host] ?? dark.all;

async function updateDark() {
  const dark = await getDark();
  const hosts = on => Object.keys(dark.sites).filter(h => dark.sites[h] === on).map(h => `*://${h}/*`);
  const matches = dark.all ? ["http://*/*", "https://*/*"] : hosts(true);
  await chrome.scripting.unregisterContentScripts({ ids: ["dark"] }).catch(() => {});
  if (matches.length) {
    await chrome.scripting.registerContentScripts([
      { id: "dark", matches, excludeMatches: dark.all ? hosts(false) : [], css: ["dark.css"], js: ["dark.js"], runAt: "document_start" },
    ]);
  }
}

async function setDark(tab, { on, all }) {
  const host = page(tab.url).hostname;
  const dark = await getDark();
  if (all !== undefined) {
    dark.all = all;
    dark.sites = {};
  } else if (on === dark.all) {
    delete dark.sites[host];
  } else {
    dark.sites[host] = on;
  }
  const before = await getDark();
  await local.set({ dark });
  await updateDark();
  for (const t of await chrome.tabs.query({ url: ["http://*/*", "https://*/*"] })) {
    const name = page(t.url).hostname;
    const now = isDark(dark, name);
    if (now === isDark(before, name)) continue;
    const target = { tabId: t.id };
    try {
      if (now) {
        await chrome.scripting.insertCSS({ target, files: ["dark.css"] });
        await chrome.scripting.executeScript({ target, files: ["dark.js"] });
      } else {
        // A style that came with the page cannot be taken away again.
        await chrome.scripting.executeScript({ target, func: () => (document.documentElement.dataset.astraOff = "") });
      }
    } catch {
      // A page that extensions may not touch.
    }
  }
}

// Website notifications. The helper keeps the subscriptions; "notify" holds the
// origins that the user turned on.

const getNotify = async () => (await local.get({ notify: [] })).notify;

async function push({ cmd, key }, sender) {
  const origin = sender.origin;
  if (!origin?.startsWith("https://") || !(await getNotify()).includes(origin)) return { ok: false, off: true };
  if (cmd === "subscribe") {
    return helper({ cmd, key, url: await startPage(sender.tab), name: siteName(sender.tab) });
  }
  if (cmd === "unsubscribe") return helper({ cmd, origin });
  const { sites } = await helper({ cmd: "sites" });
  return { ok: true, site: sites.find(s => s.origin === origin && s.endpoint) ?? null };
}

/** Adds an origin to the lists that are named true, and takes it from the others. */
async function notifyLists(origin, change) {
  const lists = await local.get({ notify: [], notifyAdd: [], notifyNo: [] });
  for (const [name, on] of Object.entries(change)) {
    lists[name] = lists[name].filter(o => o !== origin);
    if (on) lists[name].push(origin);
  }
  await local.set(lists);
}

/** What notify.js and the Notifications page ask for. notifyAdd: wanted, but
 * the website has no leave yet. notifyNo: do not ask there again. */
function notifyWish(message, sender) {
  const ours = sender.url?.startsWith(chrome.runtime.getURL("notifications.html"));
  if (message?.notifyHere && sender.tab && sender.origin?.startsWith("https://")) return commands.notify(sender.tab, { on: true });
  if (message?.notifyNo && sender.tab) return notifyLists(sender.origin, { notifyAdd: false, notifyNo: true });
  if (message?.notifyAdd && ours) return notifyLists(message.notifyAdd, { notifyAdd: true, notifyNo: false });
  if (message?.notifyRemove && ours) return forgetNotify(message.notifyRemove);
  return null;
}
async function forgetNotify(origin) {
  await notifyLists(origin, { notify: false, notifyAdd: false, notifyNo: true });
  return helper({ cmd: "unsubscribe", origin });
}

/** Tells the helper which websites are open, so that nothing shows twice. */
let lastOpen = null;
async function tellOpen() {
  // WhatsApp also when it is not in the list: the one without a window waits
  // while it is open here.
  const notify = [...await getNotify(), "https://web.whatsapp.com"];
  const tabs = await chrome.tabs.query({ url: "https://*/*", discarded: false });
  const origins = [...new Set(tabs.map(t => new URL(t.url).origin))].filter(o => notify.includes(o)).sort();
  if (String(origins) === lastOpen) return;
  lastOpen = String(origins);
  await helper({ cmd: "open", origins }).catch(() => {});
}
chrome.tabs.onUpdated.addListener((_id, change) => {
  if (change.url || change.discarded !== undefined || change.status === "complete") tellOpen();
});
chrome.tabs.onRemoved.addListener(tellOpen);

// Websites as apps

/** The page an app starts with: the website's own choice, or this one. */
async function startPage(tab) {
  const { start } = await describe(tab);
  return start;
}

const siteName = tab => {
  const u = new URL(tab.url);
  const known = { "web.whatsapp.com": "WhatsApp" };
  return known[u.hostname] ?? u.hostname.replace(/^www\./, "");
};

async function describe(tab) {
  const url = new URL(tab.url);
  const out = { name: siteName(tab), start: url.origin + "/", icons: [] };
  let found;
  try {
    [{ result: found }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => ({
        manifest: document.querySelector("link[rel~=manifest]")?.href,
        name: document.querySelector("meta[name=application-name], meta[property='og:site_name']")?.content,
        icons: [...document.querySelectorAll("link[rel~=icon], link[rel=apple-touch-icon]")].map(l => ({
          src: l.href,
          size: l.rel.includes("apple") ? 180 : parseInt(l.sizes?.value) || 16,
        })),
      }),
    });
  } catch {
    return out;
  }
  out.name = found?.name?.trim() || out.name;
  out.icons = found?.icons ?? [];
  if (found?.manifest) {
    try {
      const m = await (await fetch(found.manifest, { credentials: "include" })).json();
      out.name = m.short_name || m.name || out.name;
      const start = new URL(m.start_url ?? "/", found.manifest);
      if (start.origin === url.origin) out.start = start.href;
      for (const i of m.icons ?? []) {
        if ((i.purpose ?? "any").includes("any")) {
          out.icons.push({ src: new URL(i.src, found.manifest).href, size: parseInt(i.sizes) || 16 });
        }
      }
    } catch {
      // No usable manifest.
    }
  }
  return out;
}

async function drawIcon(icons) {
  icons.sort((a, b) => b.size - a.size);
  for (const { src } of icons.slice(0, 6)) {
    try {
      const picture = await createImageBitmap(await (await fetch(src)).blob());
      const canvas = new OffscreenCanvas(256, 256);
      const g = canvas.getContext("2d");
      const scale = Math.min(256 / picture.width, 256 / picture.height);
      const [w, h] = [picture.width * scale, picture.height * scale];
      g.imageSmoothingQuality = "high";
      g.drawImage(picture, (256 - w) / 2, (256 - h) / 2, w, h);
      const bytes = new Uint8Array(await (await canvas.convertToBlob()).arrayBuffer());
      let text = "";
      for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
      return btoa(text);
    } catch {
      // Try the next one.
    }
  }
  return null;
}

// Saving a website: the bookmarks bar belongs to the ad blocker's extension,
// which is part of the browser, and the list of the start page to that one.

const done = reply => {
  if (!reply?.ok) throw new Error(reply?.error ?? "No answer");
  return reply;
};
const bookmark = (action, details) => chrome.runtime.sendMessage(SHIELDS, { astra: "bookmark", action, ...details }).then(done);
const startSite = (action, details) => chrome.runtime.sendMessage(START, { cmd: "site", action, ...details }).then(done);

async function savedWhere(tab) {
  const [bookmarks, start] = await Promise.all([bookmark("has", { url: tab.url }), startSite("has", { url: tab.url })]);
  return { bookmarks: bookmarks.has, start: start.has };
}

async function saveSite(tab, where, on) {
  if (!page(tab.url)) throw new Error("Only websites can be saved.");
  const { url } = tab;
  const action = on ? "add" : "remove";
  if (where === "bookmarks") return bookmark(action, { url, name: tab.title || siteName(tab) });
  const { pathname, search } = new URL(url);
  const front = pathname === "/" && !search;
  return startSite(action, { url, name: on && front ? (await describe(tab)).name : tab.title || siteName(tab) });
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "language", title: "Switch between English and original", contexts: ["page"], documentUrlPatterns: ["http://*/*", "https://*/*"],
    });
    chrome.contextMenus.create({
      id: "save", title: "Save this website…", contexts: ["page"], documentUrlPatterns: ["http://*/*", "https://*/*"],
    });
  });
});
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if (info.menuItemId === "language" && tab) return switchLanguage(tab);
  if (info.menuItemId !== "save" || !tab) return;
  const ask = () => chrome.tabs.sendMessage(tab.id, { askWhereToSave: tab.title || tab.url }, { frameId: 0 });
  try {
    await ask();
  } catch {
    // The page is older than this extension.
    await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["card.js", "save.js"] });
    await ask().catch(() => {});
  }
});

// Websites in English, see english.js. Where a page was left for its English
// version is known until the browser closes, for the way back.

async function switchLanguage(tab) {
  const key = `english:${tab.id}`;
  const { [key]: from } = await chrome.storage.session.get(key);
  if (!from) return chrome.tabs.sendMessage(tab.id, { switchLanguage: true }, { frameId: 0 }).catch(() => {});
  const { english } = await local.get({ english: {} });
  await local.set({ english: { ...english, [new URL(from).hostname]: "original" } });
  await chrome.storage.session.remove(key);
  await chrome.tabs.update(tab.id, { url: from });
}
chrome.tabs.onRemoved.addListener(id => chrome.storage.session.remove(`english:${id}`));

async function translate(texts) {
  if (!texts.length || texts.length > 100 || !texts.every(t => typeof t === "string")) return { ok: false };
  const body = new URLSearchParams(texts.map(t => ["q", t]));
  const url = "https://translate.googleapis.com/translate_a/t?client=gtx&sl=auto&tl=en&format=text";
  const reply = await fetch(url, { method: "POST", body, credentials: "omit", referrerPolicy: "no-referrer" });
  if (!reply.ok) throw new Error(`The translation service answered ${reply.status}`);
  const out = (await reply.json()).map(t => (Array.isArray(t) ? t[0] : t));
  return { ok: out.length === texts.length, texts: out };
}

// Containers, for the start page

containers.onTemporary(privateTabs.add);

async function containerRequest({ session, start, links, fresh, openPrivate, isTemporary, window, lock, askStart }, tab) {
  if (typeof askStart === "boolean") await local.set({ askStart });
  if (lock) {
    const done = await spaces.setLock(lock);
    if (!done.ok) return done;
  }
  // A window of a container stays in it.
  if (session !== undefined && session !== "temporary" && (await spaces.inSpace(tab))) window = session;
  if (window !== undefined) {
    await spaces.open(window);
    session = undefined;
  }
  if (openPrivate && tab) await privateTabs.open(tab.windowId);
  if (isTemporary && tab) await privateTabs.add(tab.id);
  if (start !== undefined || links !== undefined) {
    const wish = { ...(await containers.wish()), ...(start !== undefined && { start }), ...(links !== undefined && { links }) };
    const saved = await helper({ cmd: "containers", ...wish });
    if (!saved?.ok) throw new Error(saved?.error ?? "Not saved");
    await local.set({ containerWish: wish });
  }
  if (session !== undefined) await (tab ? containers.switchTo(session, tab) : containers.setTarget(session));
  else if (fresh) await containers.refresh();
  else await containers.settled();
  return { ok: true, ...(tab && (await privateTabs.isPrivate(tab.id)) && { mine: "temporary" }), ...(await containers.seen()), ...(await containers.wish()), ...(await spaces.state()) };
}

// Requests of the Shields panel, which belongs to the ad blocker.

const commands = {
  async state(tab) {
    const url = page(tab.url);
    if (!url) return {};
    const [dark, notify, info] = await Promise.all([getDark(), getNotify(), helper({ cmd: "info" }).catch(() => null)]);
    return {
      dark: isDark(dark, url.hostname),
      darkAll: dark.all,
      notify: notify.includes(url.origin),
      secure: url.protocol === "https:",
      app: Boolean(info?.apps.some(a => new URL(a).origin === url.origin)),
      helper: Boolean(info),
    };
  },
  dark: setDark,
  saved: savedWhere,
  async save(tab, { where, on }) {
    await saveSite(tab, where, on);
    return { ok: true };
  },
  async app(tab, { on }) {
    if (!on) {
      const { apps } = await helper({ cmd: "info" });
      for (const url of apps.filter(a => new URL(a).origin === new URL(tab.url).origin)) await helper({ cmd: "app-remove", url });
      return { ok: true };
    }
    const { name, start, icons } = await describe(tab);
    const reply = await helper({ cmd: "app-add", url: start, name, icon: await drawIcon(icons) });
    return { ...reply, name };
  },
  async notify(tab, { on }) {
    const { origin } = new URL(tab.url);
    if (on) await notifyLists(origin, { notify: true, notifyAdd: false, notifyNo: false });
    else await forgetNotify(origin);
    // The website subscribes, or stops doing so, when it loads.
    await chrome.tabs.reload(tab.id);
    return { ok: true };
  },
  async whatsnew() {
    await chrome.tabs.create({ url: "whatsnew.html" });
  },
  async notifications() {
    await chrome.tabs.create({ url: "notifications.html" });
  },
};

chrome.runtime.onMessageExternal.addListener((message, sender, reply) => {
  if (sender.id === START && message?.cmd === "notifications") {
    commands.notifications().then(() => reply({ ok: true }));
    return true;
  }
  if (sender.id === START && message?.cmd === "containers") {
    containerRequest(message, sender.tab).then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  if (sender.id === START && message?.cmd === "dark") {
    (async () => {
      const dark = await getDark();
      if (typeof message.all === "boolean" && message.all !== dark.all) {
        await local.set({ dark: { ...dark, all: message.all } });
        await updateDark();
      }
      reply({ ok: true, all: message.all ?? dark.all });
    })();
    return true;
  }
  if (sender.id === START && message?.cmd === "low-memory") {
    helper({ cmd: "low-memory", on: message.on }).then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  if (sender.id !== SHIELDS || !Object.hasOwn(commands, message?.cmd)) return false;
  chrome.tabs
    .get(message.tabId)
    .then(tab => commands[message.cmd](tab, message))
    .then(r => reply(r ?? { ok: true }))
    .catch(e => reply({ ok: false, error: String(e?.message ?? e) }));
  return true;
});

// Passwords. Seen ones are only in memory here, until the user answers.

const seenPasswords = new Map();
const seenNames = new Map();
const getNever = async () => (await local.get({ neverSave: [] })).neverSave;

async function password(message, sender) {
  const id = sender.tab.id;
  const { origin } = sender;
  if (!/^https?:/.test(origin ?? "")) return { ok: false };
  if (message.do === "name") {
    seenNames.set(id, { origin, username: message.username });
  } else if (message.do === "seen") {
    const known = seenNames.get(id);
    const username = message.username || (known?.origin === origin ? known.username : "");
    const waiting = seenPasswords.has(id) && !seenPasswords.get(id).asked;
    seenPasswords.set(id, { origin, username, password: message.password, asked: false });
    if (!waiting) offer(id);
  } else {
    const entry = seenPasswords.get(id);
    seenPasswords.delete(id);
    if (!entry) return { ok: false };
    if (message.do === "never") await local.set({ neverSave: [...new Set([...(await getNever()), entry.origin])] });
    if (message.do === "save") {
      return chrome.runtime.sendMessage(SHIELDS, {
        astra: "save-password", url: `${entry.origin}/`, username: entry.username, password: entry.password,
      });
    }
  }
  return { ok: true };
}

/** Asks once the sign-in seems to have worked: its password field is gone. */
async function offer(id) {
  const top = { frameId: 0 };
  for (let tries = 0; tries < 16; tries++) {
    await new Promise(r => setTimeout(r, 700));
    const entry = seenPasswords.get(id);
    const tab = await chrome.tabs.get(id).catch(() => null);
    if (!entry || !tab) break;
    if (tab.status !== "complete") continue;
    if ((await chrome.tabs.sendMessage(id, { passwordFieldVisible: true }, top).catch(() => true)) !== false) continue;
    const on = await chrome.runtime.sendMessage(SHIELDS, { astra: "passwords-enabled" }).catch(() => null);
    if (!on?.ok || (await getNever()).includes(entry.origin)) break;
    entry.asked = true;
    await chrome.tabs.sendMessage(id, { askToSave: { username: entry.username, host: new URL(entry.origin).host } }, top).catch(() => {});
    return;
  }
  seenPasswords.delete(id);
}
chrome.tabs.onRemoved.addListener(id => {
  seenPasswords.delete(id);
  seenNames.delete(id);
});

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (message?.space && sender.id === chrome.runtime.id) {
    const own = sender.url?.startsWith(chrome.runtime.getURL(""));
    if (!own && message.space !== "page") return false;
    spaces.message(message, sender.tab).then(reply, () => reply(null));
    return true;
  }
  if (message?.pickSpace && sender.tab && sender.url?.startsWith(chrome.runtime.getURL("open.html"))) {
    spaces.pick(message.pickSpace, sender.tab).catch(e => console.warn("Reefora:", e));
    return false;
  }
  if (message?.openLink && sender.tab && sender.url?.startsWith(chrome.runtime.getURL("open.html"))) {
    if (page(message.openLink)) containers.openLink(message.openLink, sender.tab);
    return false;
  }
  if (message?.english && sender.tab && page(message.english.from)?.origin === sender.origin) {
    chrome.storage.session.set({ [`english:${sender.tab.id}`]: message.english.from });
    return false;
  }
  if (message?.isPrivate && sender.tab) {
    privateTabs.isPrivate(sender.tab.id).then(reply);
    return true;
  }
  if (Array.isArray(message?.translate) && sender.tab) {
    translate(message.translate).then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  const wish = notifyWish(message, sender);
  if (wish) {
    wish.then(r => reply(r ?? { ok: true }), e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  if (Array.isArray(message?.save) && sender.tab) {
    (async () => {
      const tab = await chrome.tabs.get(sender.tab.id);
      for (const where of message.save) await saveSite(tab, where, true);
      return { ok: true };
    })().then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  if (message?.password && sender.tab) {
    password(message.password, sender).then(reply, e => reply({ ok: false, error: String(e?.message ?? e) }));
    return true;
  }
  if (!message?.push || !sender.tab) return false;
  push(message.push, sender)
    .then(reply)
    .catch(e => reply({ ok: false, error: String(e?.message ?? e) }));
  return true;
});

chrome.action.onClicked.addListener(() => commands.whatsnew());

// Picture-in-picture

chrome.commands.onCommand.addListener(async (command, tab) => {
  if (command !== "picture-in-picture" || !tab) return;
  await chrome.scripting.executeScript({
    target: { tabId: tab.id, allFrames: true },
    func: async () => {
      if (document.pictureInPictureElement) return document.exitPictureInPicture();
      const videos = [...document.querySelectorAll("video")].filter(v => v.readyState > 0 && v.videoWidth);
      const area = v => v.clientWidth * v.clientHeight;
      const best = videos.sort((a, b) => !b.paused - !a.paused || area(b) - area(a))[0];
      if (!best) return;
      best.disablePictureInPicture = false;
      await best.requestPictureInPicture();
    },
  });
});

// Start and updates

async function forgetOldVideos() {
  const all = Object.entries(await local.get(null)).filter(([k]) => k.startsWith("video:"));
  const old = all.sort((a, b) => b[1].at - a[1].at).slice(KEEP_VIDEOS);
  await local.remove(old.map(([k]) => k));
}

chrome.runtime.onInstalled.addListener(async ({ reason }) => {
  await updateDark();
  const { version } = chrome.runtime.getManifest();
  const { lastVersion } = await local.get("lastVersion");
  if (lastVersion === version) return;
  await local.set({ lastVersion: version, updatedAt: Date.now() });
  // Astra 1 had another profile, so coming from it looks like a new install.
  const updated = lastVersion || (reason === "install" && (await helper({ cmd: "info" }).catch(() => null))?.upgraded);
  if (updated) await commands.whatsnew();
  if (updated) containers.refresh().then(spaces.tell).catch(() => {});
  else if (reason === "install") await local.set({ welcome: true }).then(() => setTimeout(welcome, 3000));
});

// The introduction for new users, after the browser's own first questions.
async function welcome() {
  const { welcome: waiting } = await local.get("welcome");
  if (!waiting) return;
  const tabs = await chrome.tabs.query({});
  if (tabs.some(t => /^chrome:\/\/setup/.test(t.url || t.pendingUrl))) return;
  await local.remove("welcome");
  chrome.runtime.sendMessage(START, { cmd: "welcome" }).catch(() => {});
}
chrome.tabs.onUpdated.addListener((_, change) => change.url && welcome());
chrome.tabs.onRemoved.addListener((_, { isWindowClosing }) => isWindowClosing || welcome());
chrome.runtime.onStartup.addListener(() => Promise.all([updateDark(), forgetOldVideos(), tellOpen(), containers.started(), privateTabs.started(), spaces.started()]));
// Without this, an update waits for the next start of the browser.
chrome.runtime.onUpdateAvailable.addListener(() => chrome.runtime.reload());
