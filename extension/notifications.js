// SPDX-License-Identifier: GPL-3.0-only
// Which websites may notify while the browser is closed, and adding one.

const $ = id => document.getElementById(id);
const local = chrome.storage.local;
const POPULAR = {
  WhatsApp: "https://web.whatsapp.com/",
  Telegram: "https://web.telegram.org/a/",
  Messenger: "https://www.messenger.com/",
  Instagram: "https://www.instagram.com/",
  Facebook: "https://www.facebook.com/",
  Discord: "https://discord.com/app",
  X: "https://x.com/",
  YouTube: "https://www.youtube.com/",
};
const helper = request =>
  chrome.runtime.sendNativeMessage("io.github.astrabrowser.notify", request).catch(e => ({ ok: false, error: e.message }));
const button = (text, onclick) => Object.assign(document.createElement("button"), { type: "button", textContent: text, onclick });
const nameOf = origin => Object.entries(POPULAR).find(([, url]) => new URL(url).origin === origin)?.[0] ?? new URL(origin).host;

async function add(text) {
  let url;
  try {
    url = new URL(/^[a-z]+:\/\//i.test(text) ? text : `https://${text}`);
  } catch {}
  if (!url || !url.hostname.includes(".") || !/^https?:$/.test(url.protocol)) {
    $("error").textContent = "This is not a website address.";
    return;
  }
  url.protocol = "https:";
  $("error").textContent = "";
  // The website itself has to be open to ask for leave.
  await chrome.runtime.sendMessage({ notifyAdd: url.origin });
  await chrome.tabs.create({ url: url.href });
}

/** The small WhatsApp without a window. reply.ring: none, "signin" or "on". */
function showCalls({ ok, ring }) {
  $("calls").hidden = !ok;
  $("calls-state").textContent = {
    on: "On. It starts by itself when WhatsApp is not open in Reefora.",
    signin: "Not finished: link your phone in the WhatsApp window that opened.",
  }[ring] ?? "";
  const buttons = [button(ring === "signin" ? "Open the window" : "Turn on", () => turnCalls(true))];
  if (ring) buttons.push(button("Turn off", () => turnCalls(false)));
  if (ring === "on") buttons.shift();
  if (!ring) buttons[0].className = "main";
  $("calls-turn").replaceChildren(...buttons);
}
async function turnCalls(on) {
  const reply = await helper({ cmd: "ring", on });
  $("error").textContent = reply.ok ? "" : `That did not work: ${reply.error}`;
  show();
}

async function show() {
  const [{ notify, notifyAdd }, reply] = await Promise.all([local.get({ notify: [], notifyAdd: [] }), helper({ cmd: "sites" })]);
  const ready = new Map((reply.sites ?? []).filter(s => s.endpoint).map(s => [s.origin, s.url]));
  if (!reply.ok) $("error").textContent = `Reefora's notification service did not answer: ${reply.error}`;
  showCalls(reply);
  const origins = [...new Set([...notify, ...notifyAdd])];
  $("list").replaceChildren(...origins.map(origin => {
    const li = document.createElement("li");
    const text = document.createElement("div");
    text.append(Object.assign(document.createElement("strong"), { textContent: nameOf(origin) }));
    text.append(Object.assign(document.createElement("small"), {
      textContent: ready.has(origin)
        ? "On, also while Reefora is closed"
        : notify.includes(origin)
          ? "On while its page is open. For more, sign in and turn on notifications in the website's own settings."
          : "Not finished: open it and choose Turn on",
    }));
    li.append(text, button("Open", () => chrome.tabs.create({ url: ready.get(origin) ?? `${origin}/` })), button("Remove", async () => {
      await chrome.runtime.sendMessage({ notifyRemove: origin });
      show();
    }));
    return li;
  }));
  $("none").hidden = origins.length > 0;
  $("quick").replaceChildren(...Object.entries(POPULAR)
    .filter(([, url]) => !origins.includes(new URL(url).origin))
    .map(([name, url]) => button(name, () => add(url))));
}

$("add").onsubmit = e => {
  e.preventDefault();
  const text = $("address").value.trim();
  if (text) add(text);
};
local.onChanged.addListener(show);
document.addEventListener("visibilitychange", () => document.hidden || show());
show();
// Linking the phone happens in another window.
setInterval(() => document.hidden || $("calls-state").textContent.startsWith("Not") && show(), 3000);
