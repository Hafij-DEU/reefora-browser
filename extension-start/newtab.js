// SPDX-License-Identifier: GPL-3.0-only
// The start page: search, the user's sites, and sites that are visited often.

const $ = id => document.getElementById(id);
const local = chrome.storage.local;

const COLORS = {
  "youtube.com": "#d9191c", "web.whatsapp.com": "#128c4b", "mail.google.com": "#ffffff", "google.com": "#ffffff",
  "github.com": "#0b0d10", "wikipedia.org": "#f3f3f3", "reddit.com": "#e03d00", "facebook.com": "#1769e0", "x.com": "#000000",
  "instagram.com": "#c02a72", "linkedin.com": "#0a62b8", "netflix.com": "#a90910", "amazon.com": "#222e3d", "chatgpt.com": "#0d0d0d",
  "claude.ai": "#c4603c", "drive.google.com": "#ffffff", "maps.google.com": "#ffffff", "twitch.tv": "#7a35e0", "discord.com": "#4b57d6",
};
const WORDS = { "mail.google.com": "Gmail", "web.whatsapp.com": "WhatsApp", "drive.google.com": "Drive", "maps.google.com": "Maps" };
let start = { ...DEFAULTS };
const save = change => local.set({ start: Object.assign(start, change) });
// Another start page, or "Save this website", changed the list.
chrome.storage.onChanged.addListener(({ start: change }) => {
  if (!change?.newValue || JSON.stringify(change.newValue.sites) === JSON.stringify(start.sites)) return;
  start.sites = change.newValue.sites;
  showSites();
  showOften();
});

const make = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
};
const icon = path => {
  const t = document.createElement("template");
  t.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
  return t.content.firstChild;
};
const PENCIL = "m5 19 1-4L16 5l3 3L9 18zM14 7l3 3";
const CROSS = "m6 6 12 12M18 6 6 18";
const PLUS = "M12 4v16M4 12h16";

/** The address that the text means, or null when it is something to search for. */
function toUrl(text, always = false) {
  text = text.trim();
  if (!text || (/\s/.test(text) && !/^https?:\/\//i.test(text))) return null;
  const known = /^https?:\/\//i.test(text);
  const isLocal = /^(localhost|\d+(\.\d+){3})(:\d+)?(\/|$)/i.test(text);
  if (!known && !isLocal && !always && !/^[^\s/?#@]+\.[a-z]{2,}(:\d+)?([/?#]|$)/i.test(text)) return null;
  try {
    const url = new URL(known ? text : (isLocal ? "http://" : "https://") + text);
    return /^https?:$/.test(url.protocol) && (url.hostname.includes(".") || isLocal || known) ? url.href : null;
  } catch {
    return null;
  }
}
const hostOf = url => new URL(url).hostname.replace(/^www\./, "");

// Tiles

const luminance = hex => {
  const [r, g, b] = [1, 3, 5].map(i => (parseInt(hex.slice(i, i + 2), 16) / 255) ** 2.2);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

/** The strongest colour of the website's icon, when the browser has one. */
async function iconColor(url) {
  const at = chrome.runtime.getURL(`/_favicon/?pageUrl=${encodeURIComponent(url)}&size=32`);
  const picture = await createImageBitmap(await (await fetch(at)).blob());
  const g = new OffscreenCanvas(16, 16).getContext("2d");
  g.drawImage(picture, 0, 0, 16, 16);
  const { data } = g.getImageData(0, 0, 16, 16);
  const sum = [0, 0, 0, 0];
  for (let i = 0; i < data.length; i += 4) {
    const c = data.subarray(i, i + 3);
    const weight = ((Math.max(...c) - Math.min(...c)) * data[i + 3]) / 255;
    if (weight < 40) continue;
    for (let k = 0; k < 3; k++) sum[k] += c[k] * weight;
    sum[3] += weight;
  }
  if (!sum[3]) return null;
  return "#" + sum.slice(0, 3).map(v => Math.round(v / sum[3]).toString(16).padStart(2, "0")).join("");
}

function face(url) {
  const host = hostOf(url);
  const word = WORDS[host] ?? host;
  const e = make("span", { className: "face", textContent: word });
  e.style.fontSize = `${Math.max(11, Math.min(22, 215 / word.length))}px`;
  const paint = color => {
    e.style.background = color;
    e.style.color = luminance(color) > 0.3 ? "#1b1c25" : "#fff";
  };
  let hash = 7;
  for (const c of host) hash = (hash * 31 + c.charCodeAt(0)) % 9973;
  paint(COLORS[host] ?? ["#31456e", "#6a3d78", "#1f6a62", "#8a4a2e", "#7a2f4c", "#3d5a2c"][hash % 6]);
  if (!COLORS[host]) iconColor(url).then(c => c && paint(c), () => {});
  return e;
}

function tile({ name, url }, ...tools) {
  const link = make("a", { href: url, title: name, draggable: false }, face(url), make("span", { className: "name", textContent: name }));
  return make("div", { className: "tile" }, link, make("div", { className: "tools" }, ...tools));
}
const tool = (label, path, onclick) => {
  const b = make("button", { type: "button", title: label, onclick }, icon(path));
  b.setAttribute("aria-label", label);
  return b;
};

function showSites() {
  const tiles = start.sites.map((site, i) => {
    const t = tile(
      site,
      tool(`Edit ${site.name}`, PENCIL, () => edit(i)),
      tool(`Remove ${site.name}`, CROSS, async () => {
        await save({ sites: start.sites.filter((_, k) => k !== i) });
        showSites();
        showOften();
      }),
    );
    t.draggable = true;
    t.ondragstart = e => e.dataTransfer.setData("text/astra-tile", String(i));
    t.ondragover = e => {
      if (!e.dataTransfer.types.includes("text/astra-tile")) return;
      e.preventDefault();
      t.classList.add("over");
    };
    t.ondragleave = () => t.classList.remove("over");
    t.ondrop = async e => {
      e.preventDefault();
      const sites = [...start.sites];
      const [moved] = sites.splice(Number(e.dataTransfer.getData("text/astra-tile")), 1);
      sites.splice(i, 0, moved);
      await save({ sites });
      showSites();
    };
    return t;
  });
  const add = make("button", { type: "button", className: "add", onclick: () => edit(-1) },
    make("span", { className: "face" }, icon(PLUS)), make("span", { className: "name", textContent: "Add a site" }));
  $("sites").replaceChildren(...tiles, make("div", { className: "tile" }, add));
}

async function showOften() {
  const taken = new Set([...start.sites.map(s => hostOf(s.url)), ...start.hidden]);
  const sites = [];
  for (const { title, url } of start.often ? await chrome.topSites.get() : []) {
    if (!/^https?:/.test(url) || taken.has(hostOf(url))) continue;
    taken.add(hostOf(url));
    sites.push({ name: title || hostOf(url), url });
  }
  $("suggestions").replaceChildren(...sites.slice(0, 6).map(site =>
    tile(site, tool(`Do not suggest ${site.name}`, CROSS, async () => {
      await save({ hidden: [...start.hidden, hostOf(site.url)] });
      showOften();
    }))));
  $("often").hidden = !sites.length;
}

function edit(i) {
  const site = start.sites[i];
  $("editorTitle").textContent = site ? "Edit site" : "Add a site";
  $("siteUrl").value = site?.url ?? "";
  $("siteName").value = site?.name ?? "";
  $("siteError").textContent = "";
  $("editor").querySelector("form").onsubmit = async e => {
    if (e.submitter?.value === "cancel") return;
    const url = toUrl($("siteUrl").value, true);
    if (!url) {
      e.preventDefault();
      $("siteError").textContent = "This is not a web address.";
      return;
    }
    const entry = { name: $("siteName").value.trim() || hostOf(url), url };
    await save({ sites: site ? start.sites.map((s, k) => (k === i ? entry : s)) : [...start.sites, entry] });
    showSites();
    showOften();
  };
  // Enter must save, not press the first button.
  $("editor").onkeydown = e => {
    if (e.key !== "Enter" || e.target.tagName !== "INPUT") return;
    e.preventDefault();
    $("editor").querySelector(".primary").click();
  };
  $("editor").showModal();
}

// Search

function showEngine() {
  const [name, icon] = ENGINES[start.engine] ?? ENGINES.browser;
  $("engine").firstElementChild.src = icon;
  $("engine").setAttribute("aria-label", `Search with: ${name}. Change`);
  $("engine").title = `Search with: ${name}`;
  $("query").placeholder = start.engine === "browser" ? "Search the web" : `Search with ${name}`;
  $("engines").replaceChildren(...Object.entries(ENGINES).map(([key, [label, picture]]) => {
    const b = make("img", { className: "badge", src: picture, alt: "" });
    const item = make("button", { type: "button", onclick: async () => {
      await save({ engine: key });
      showEngine();
      openEngines(false);
      $("query").focus();
    } }, b, label);
    item.setAttribute("role", "menuitemradio");
    item.setAttribute("aria-checked", key === start.engine);
    return item;
  }));
}
function openEngines(on) {
  $("engines").hidden = !on;
  $("engine").setAttribute("aria-expanded", on);
  if (on) ($("engines").querySelector("[aria-checked=true]") ?? $("engines").firstChild).focus();
}
$("engine").onclick = () => openEngines($("engines").hidden);
$("engines").onkeydown = e => {
  const items = [...$("engines").children];
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (step) {
    e.preventDefault();
    items.at((items.indexOf(document.activeElement) + step) % items.length).focus();
  } else if (e.key === "Escape") {
    openEngines(false);
    $("engine").focus();
  }
};
document.addEventListener("pointerdown", e => {
  if (!e.target.closest("#engines, #engine")) openEngines(false);
});
$("search").onsubmit = e => {
  e.preventDefault();
  const text = $("query").value.trim();
  if (!text) return;
  const url = toUrl(text);
  const engine = ENGINES[start.engine]?.[2];
  if (url) location.href = url;
  else if (engine) location.href = engine.includes("%s") ? engine.replace("%s", () => encodeURIComponent(text)) : engine + encodeURIComponent(text);
  else chrome.search.query({ text, disposition: "CURRENT_TAB" });
};

// Background

async function showPicture() {
  const { picture } = start;
  let image = "none";
  if (picture === "own") {
    const { startPicture } = await local.get("startPicture");
    if (startPicture) image = `url("${startPicture}")`;
  } else if (picture !== "plain") {
    image = `url("backgrounds/${picture}.webp")`;
  }
  document.body.style.backgroundImage = image;
}
function showPictures() {
  const choices = PICTURES.map(name => {
    const b = make("button", { type: "button", onclick: () => pick(name) });
    b.setAttribute("aria-label", name);
    if (name === "plain") b.textContent = "Plain";
    else b.style.backgroundImage = `url("backgrounds/${name}-small.webp")`;
    b.setAttribute("aria-checked", name === start.picture);
    return b;
  });
  const own = make("button", { type: "button", textContent: "Your picture…", onclick: () => $("ownPicture").click() });
  own.setAttribute("aria-checked", start.picture === "own");
  for (const b of [...choices, own]) b.setAttribute("role", "radio");
  $("pictures").replaceChildren(...choices, own);
}
async function pick(picture) {
  await save({ picture });
  showPicture();
  showPictures();
}
$("ownPicture").onchange = async () => {
  const [file] = $("ownPicture").files;
  if (!file) return;
  // Not larger than needed, because it is in memory with every new tab.
  const source = await createImageBitmap(file).catch(() => null);
  if (!source) return;
  const scale = Math.min(1, 1920 / source.width);
  const canvas = new OffscreenCanvas(Math.round(source.width * scale), Math.round(source.height * scale));
  canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
  const reader = new FileReader();
  reader.onload = async () => {
    await local.set({ startPicture: reader.result });
    await pick("own");
  };
  reader.readAsDataURL(await canvas.convertToBlob({ type: "image/webp", quality: 0.86 }));
};
$("notifications").onclick = () => chrome.runtime.sendMessage("@ASTRA_ID@", { cmd: "notifications" });
// Containers

const askContainers = request => chrome.runtime.sendMessage("@ASTRA_ID@", { cmd: "containers", ...request });
const css = color => (color === undefined ? "transparent" : "#" + (color & 0xffffff).toString(16).padStart(6, "0"));
let containers = { list: [], target: "none" };

// Each container has its own localStorage, so a page can keep there which one
// it is in. A new page is where new tabs open.
function here() {
  if (containers.mine) localStorage.setItem("container", containers.mine);
  const known = localStorage.getItem("container");
  if (known === "none" || known === "temporary" || containers.list.some(c => c.id === known)) return known;
  if (performance.getEntriesByType("navigation")[0]?.type === "navigate") localStorage.setItem("container", containers.target);
  return containers.target;
}
function choices() {
  return [["none", "No container"], ...containers.list.map(c => [c.id, c.name, c.color]), ["temporary", "Private tabs"]];
}
function showContainers(state) {
  if (!state?.ok) throw new Error(state?.error ?? "Not available right now.");
  containers = state;
  const fill = (id, options, value) => {
    $(id).replaceChildren(...options.map(([v, text]) => new Option(text, v, false, v === value)));
    $(id).disabled = false;
  };
  const all = choices();
  showLocks(state);
  fill("cStart", all, state.start);
  fill("cLinks", [all[0], ["current", "Same as new tabs"], ...all.slice(1)], state.links);
  const [, name, color] = all.find(([id]) => id === here());
  $("containerDot").style.background = css(color);
  $("containerName").textContent = name;
  const isPrivate = here() === "temporary";
  document.body.classList.toggle("private", isPrivate);
  $("privateNote").hidden = !isPrivate;
  if (isPrivate && !state.mine) askContainers({ isTemporary: true });
}
$("privateTab").onclick = async () => {
  await allowHistory();
  askContainers({ openPrivate: true });
};
const showHistoryNote = async () => ($("privateHistory").hidden = await chrome.permissions.contains({ permissions: ["history"] }));
$("privateHistory").onclick = () => allowHistory(true).then(showHistoryNote);
showHistoryNote();
$("privateWindow").onclick = () => chrome.windows.create({ incognito: true });
async function changeContainers(request) {
  $("containersNote").textContent = "";
  for (const id of ["cStart", "cLinks"]) $(id).disabled = true;
  try {
    showContainers(await askContainers(request));
  } catch (e) {
    askContainers({}).then(showContainers, () => {});
    $("containersNote").textContent = `This did not work: ${e.message}`;
  }
}

function openContainerMenu(open) {
  $("containerMenu").hidden = !open;
  $("container").setAttribute("aria-expanded", open);
}
function containerButton(text, color, press) {
  const button = document.createElement("button");
  const dot = document.createElement("span");
  button.type = "button";
  button.role = "menuitem";
  dot.className = "dot";
  dot.style.background = css(color);
  button.append(dot, text);
  button.onclick = press;
  return button;
}
$("container").onclick = async () => {
  if (!$("containerMenu").hidden) return openContainerMenu(false);
  if (!containers.list.length) await askContainers({ fresh: true }).then(showContainers).catch(() => {});
  const now = here();
  const items = choices().map(([id, name, color]) => {
    const item = containerButton(name, color, () => {
      openContainerMenu(false);
      if (id === now && id === containers.target && id !== "temporary") return;
      // This page is closed, and one in the container takes its place.
      $("containerDot").style.background = css(color);
      $("containerName").textContent = name;
      askContainers({ session: id }).then(showContainers).catch(() => showContainers(containers));
    });
    item.role = "menuitemradio";
    item.setAttribute("aria-checked", id === now);
    return item;
  });
  const more = containerButton("Settings", undefined, () => {
    openContainerMenu(false);
    $("containers").showModal();
    changeContainers({ fresh: true });
  });
  const windows = choices().filter(([id]) => id !== "temporary").map(([id, name, color]) =>
    containerButton(`${id === "none" ? "Default" : name} in its own window`, color, () => {
      openContainerMenu(false);
      askContainers({ window: id }).catch(() => {});
    }));
  windows[0].classList.add("more");
  more.className = "rest";
  $("containerMenu").replaceChildren(...items, ...windows, more);
  openContainerMenu(true);
  items.find(i => i.getAttribute("aria-checked") === "true")?.focus();
};
document.addEventListener("click", e => {
  if (!e.target.closest("#container, #containerMenu")) openContainerMenu(false);
});
document.addEventListener("keydown", e => {
  if ($("containerMenu").hidden) return;
  const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  const items = [...$("containerMenu").children];
  if (step) {
    e.preventDefault();
    items.at((items.indexOf(document.activeElement) + step) % items.length).focus();
  } else if (e.key === "Escape") {
    openContainerMenu(false);
    $("container").focus();
  }
});
$("cStart").oninput = () => $("cStart").value === "temporary" && allowHistory();
$("cLinks").oninput = () => $("cLinks").value === "temporary" && allowHistory();
$("cStart").onchange = () => changeContainers({ start: $("cStart").value });
$("cLinks").onchange = () => changeContainers({ links: $("cLinks").value });
$("containersEdit").onclick = () => chrome.tabs.update({ url: "chrome://settings/?search=containers" });

// Passwords. See extension/spaces.js.

let lockId;
function showLocks({ list, locks, askStart }) {
  $("askStart").checked = askStart;
  $("lockList").replaceChildren(...list.map(c => {
    const button = make("button", { type: "button", className: "link", textContent: `${c.name}: ${locks.includes(c.id) ? "change or remove the password" : "set a PIN or password"}` });
    button.onclick = () => {
      lockId = c.id;
      $("lockForm").reset();
      $("lockError").textContent = "";
      $("lockTitle").textContent = `PIN or password for ${c.name}`;
      $("lockNowRow").hidden = $("lockRemove").hidden = !containers.locks.includes(c.id);
      $("lock").showModal();
    };
    return button;
  }));
}
$("askStart").onchange = () => changeContainers({ askStart: $("askStart").checked });
$("lockCancel").onclick = () => $("lock").close();
async function setLock(next) {
  $("lockError").textContent = "One moment…";
  const state = await askContainers({ lock: { id: lockId, current: $("lockNow").value, next } }).catch(e => ({ error: e.message }));
  if (!state?.ok) return void ($("lockError").textContent = state?.error ?? "This did not work.");
  showContainers(state);
  $("lock").close();
}
$("lockRemove").onclick = () => setLock("");
$("lockForm").onsubmit = e => {
  e.preventDefault();
  if ($("lockNew").value.length < 4) $("lockError").textContent = "Use at least 4 characters.";
  else if ($("lockNew").value !== $("lockAgain").value) $("lockError").textContent = "The two are not the same.";
  else setLock($("lockNew").value);
};

$("customize").onclick = () => {
  $("showOften").checked = start.often;
  showPictures();
  showLowMemory();
  $("settings").showModal();
};
/** Shows the switch as it is, or first changes it. */
async function showLowMemory(on) {
  const state = await chrome.runtime.sendMessage("@ASTRA_ID@", { cmd: "low-memory", on }).catch(() => null);
  $("lowMemory").disabled = !state?.ok;
  $("lowMemory").checked = state?.on === true;
  const now = state?.on === state?.active;
  $("lowMemoryNote").textContent = !state?.ok
    ? "Not available right now."
    : now ? "Uses about 10% less memory. Pages appear a little slower."
      : `Close Reefora and open it again to turn this ${state.on ? "on" : "off"}.`;
}
$("lowMemory").onchange = () => showLowMemory($("lowMemory").checked);
$("showOften").onchange = async () => {
  await save({ often: $("showOften").checked });
  showOften();
};
$("barEngine").onclick = () => chrome.tabs.update({ url: "chrome://settings/search" });
$("welcome").onclick = () => chrome.tabs.update({ url: chrome.runtime.getURL("welcome.html") });
$("passwords").onclick = () => chrome.tabs.update({ url: "chrome://password-manager/passwords" });

Object.assign(start, (await local.get("start")).start);
askContainers({}).then(showContainers).catch(() => {});
showPicture();
showEngine();
showSites();
showOften();
