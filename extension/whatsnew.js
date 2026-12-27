// SPDX-License-Identifier: GPL-3.0-only

const LABELS = { new: "New", improved: "Improved", fixed: "Fixed", removed: "Removed" };
const RELEASES = 4;
const NEW_FOR_MS = 3 * 24 * 60 * 60 * 1000;

const { version } = chrome.runtime.getManifest();
const { updatedAt = 0 } = await chrome.storage.local.get("updatedAt");
const { releases } = await (await fetch("changelog.json")).json();
const isNew = Date.now() - updatedAt < NEW_FOR_MS;
const dateFormat = new Intl.DateTimeFormat("en", { dateStyle: "long", timeZone: "UTC" });
const clone = id => document.getElementById(id).content.cloneNode(true).firstElementChild;

document.getElementById("version").textContent =
  `You are using version ${version}, built on Chromium ${navigator.userAgent.match(/Chrome\/(\d+)/)?.[1] ?? ""}.`;

// The installed version and the ones before it, newest first.
const first = Math.max(0, releases.findIndex(r => r.version === version));
const cards = releases.slice(first, first + RELEASES).map((release, i) => {
  const card = clone("release-template");
  card.open = i === 0;
  card.querySelector("h2").textContent = `Version ${release.version}`;
  const time = card.querySelector("time");
  time.dateTime = release.date;
  time.textContent = dateFormat.format(new Date(release.date));
  card.querySelector("ul").append(
    ...release.changes.map(({ type, text }) => {
      const item = clone("change-template");
      const kind = item.querySelector(".kind");
      kind.dataset.type = type;
      kind.textContent = LABELS[type];
      item.querySelector(".text").textContent = text;
      if (i > 0 || !isNew) item.querySelector(".new-tag").remove();
      return item;
    }),
  );
  return card;
});
document.getElementById("releases").replaceChildren(...cards);
