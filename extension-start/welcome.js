// SPDX-License-Identifier: GPL-3.0-only
// The introduction for new users. Everything set here can be changed later in a
// new tab or in the settings. Each choice counts at once, so leaving is fine.

const $ = id => document.getElementById(id);
const local = chrome.storage.local;
const ask = request => chrome.runtime.sendMessage("@ASTRA_ID@", request).catch(() => null);
const button = (text, press) => Object.assign(document.createElement("button"), { type: "button", textContent: text, onclick: press });

let start = { ...DEFAULTS, ...(await local.get("start")).start };
async function save(change) {
  // The list of sites may have changed in another tab.
  start = { ...DEFAULTS, ...(await local.get("start")).start, ...change };
  await local.set({ start });
}

// Steps

const pages = [...document.querySelectorAll("#pages section")];
let at = 0;
function show(n) {
  at = Math.max(0, Math.min(n, pages.length - 1));
  pages.forEach((p, i) => (p.hidden = i !== at));
  [...$("steps").querySelectorAll("button")].forEach((b, i) => {
    b.toggleAttribute("aria-current", i === at);
    if (i === at) b.setAttribute("aria-current", "step");
    b.classList.toggle("seen", i < at);
  });
  $("back").disabled = at === 0;
  $("next").textContent = at === 0 ? "Let’s go" : at === pages.length - 1 ? "Start browsing" : "Next";
  $("count").textContent = `${at + 1} of ${pages.length}`;
  $("pages").scrollTop = 0;
  history.replaceState(null, "", `#${at + 1}`);
}
const leave = () => chrome.tabs.update({ url: "chrome://newtab/" });
$("steps").append(...pages.map((p, i) => {
  const li = document.createElement("li");
  li.append(button(p.dataset.name, () => show(i)));
  return li;
}));
$("next").onclick = () => (at === pages.length - 1 ? leave() : show(at + 1));
$("back").onclick = () => show(at - 1);
$("skip").onclick = leave;
document.addEventListener("keydown", e => {
  if (/^(INPUT|SELECT)$/.test(e.target.tagName) || e.target.role === "radio") return;
  if (e.key === "ArrowRight") show(at + 1);
  if (e.key === "ArrowLeft") show(at - 1);
});
for (const b of document.querySelectorAll("[data-open]")) b.onclick = () => chrome.tabs.create({ url: b.dataset.open });
show((parseInt(location.hash.slice(1)) || 1) - 1);

// Look

async function showPicture() {
  let image = "none";
  if (start.picture === "own") {
    const { startPicture } = await local.get("startPicture");
    if (startPicture) image = `url("${startPicture}")`;
  } else if (start.picture !== "plain") {
    image = `url("backgrounds/${start.picture}.webp")`;
  }
  document.body.style.backgroundImage = image;
  $("pictures").replaceChildren(...PICTURES.map(name => {
    const b = button(name === "plain" ? "Plain" : "", async () => {
      await save({ picture: name });
      showPicture();
    });
    b.role = "radio";
    b.setAttribute("aria-label", name);
    b.setAttribute("aria-checked", name === start.picture);
    if (name !== "plain") b.style.backgroundImage = `url("backgrounds/${name}-small.webp")`;
    return b;
  }));
}
showPicture();
$("suggest").checked = start.often;
$("suggest").onchange = () => save({ often: $("suggest").checked });
ask({ cmd: "dark" }).then(r => ($("dark").checked = r?.all === true));
$("dark").onchange = () => ask({ cmd: "dark", all: $("dark").checked });

// Search

function showEngines() {
  $("engineList").replaceChildren(...Object.entries(ENGINES).map(([key, [name, icon]]) => {
    const b = button("", async () => {
      await save({ engine: key });
      showEngines();
    });
    b.append(Object.assign(document.createElement("img"), { className: "badge", src: icon, alt: "" }), name);
    b.role = "radio";
    b.setAttribute("aria-checked", key === start.engine);
    return b;
  }));
}
showEngines();

// Containers

function showContainers(state) {
  if (!state?.ok) return;
  $("askStart").checked = state.askStart;
  $("askStart").disabled = false;
  const all = [["none", "No container"], ...state.list.map(c => [c.id, c.name]), ["temporary", "Private tabs"]];
  const fill = (id, options, value) => {
    $(id).replaceChildren(...options.map(([v, text]) => new Option(text, v, false, v === value)));
    $(id).disabled = false;
  };
  fill("cStart", all, state.start);
  fill("cLinks", [all[0], ["current", "Same as new tabs"], ...all.slice(1)], state.links);
}
ask({ cmd: "containers", fresh: true }).then(showContainers);
$("cStart").onchange = () => ask({ cmd: "containers", start: $("cStart").value }).then(showContainers);
$("cLinks").onchange = () => ask({ cmd: "containers", links: $("cLinks").value }).then(showContainers);

for (const id of ["cStart", "cLinks"]) $(id).oninput = () => $(id).value === "temporary" && allowHistory();

$("askStart").onchange = () => ask({ cmd: "containers", askStart: $("askStart").checked }).then(showContainers);

// Every day

$("notify").onclick = () => ask({ cmd: "notifications" });
ask({ cmd: "low-memory" }).then(r => {
  $("lowMemory").disabled = !r?.ok;
  $("lowMemory").checked = r?.on === true;
});
$("lowMemory").onchange = () => ask({ cmd: "low-memory", on: $("lowMemory").checked });
