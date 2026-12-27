// SPDX-License-Identifier: GPL-3.0-only
// Takes the place of a website in a locked container. See spaces.js.
const $ = id => document.getElementById(id);
const [, id, url] = location.hash.match(/^#([\w-]+)\|(https?:.*)$/s) ?? [];
const go = () => url && location.replace(url);
const c = await chrome.runtime.sendMessage({ space: "name", id });
if (c) {
  $("name").textContent = c.name;
  $("face").textContent = c.name[0].toUpperCase();
  $("face").style.background = "#" + (c.color & 0xffffff).toString(16).padStart(6, "0");
}
$("form").onsubmit = async e => {
  e.preventDefault();
  const { ok, error } = await chrome.runtime.sendMessage({ space: "unlock", id, secret: $("secret").value });
  if (ok) return go();
  $("error").textContent = error;
  $("secret").select();
};
// Unlocked in another tab
chrome.storage.session.onChanged.addListener(({ unlocked }) => unlocked?.newValue?.includes(id) && go());
if ((await chrome.storage.session.get({ unlocked: [] })).unlocked.includes(id)) go();
