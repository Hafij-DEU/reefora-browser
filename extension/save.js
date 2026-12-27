// SPDX-License-Identifier: GPL-3.0-only
// "Save this website" of the right-click menu: asks where to keep it.
(() => {
  if (self !== top) return;
  let open = null;
  chrome.runtime.onMessage.addListener(message => {
    if (!message?.askWhereToSave) return;
    open?.close();
    const save = (...where) => async card => {
      const reply = await chrome.runtime.sendMessage({ save: where }).catch(e => ({ ok: false, error: String(e?.message ?? e) }));
      const places = where.map(w => (w === "bookmarks" ? "the bookmarks bar" : "the start page")).join(" and ");
      if (reply?.ok) card.say("Saved", `This website is on ${places} now.`, 3000);
      else card.say("Not saved", reply?.error ?? "Try again.", 6000);
    };
    open = astraCard("Save this website", message.askWhereToSave, [
      ["Bookmarks bar", "", save("bookmarks")],
      ["Start page", "", save("start")],
      ["Both", "main", save("bookmarks", "start")],
      ["Cancel", "", card => card.close()],
    ]);
  });
})();
