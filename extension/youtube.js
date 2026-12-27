// SPDX-License-Identifier: GPL-3.0-only
// YouTube: a button in the player makes the video as large as the page. Tabs and
// taskbar stay, and scrolling shows the rest of the page.
(() => {
  const root = document.documentElement;
  const KEY = "youtubeFill";
  const page = () => document.querySelector("ytd-watch-flexy");
  const sizeButton = () => document.querySelector("#movie_player .ytp-size-button");
  let on = false;
  /** Whether YouTube's own wide player was made by this script. Kept with "on",
   * because YouTube remembers its wide player too. */
  let widened = false;
  let button = null;
  let shown = false;
  let clicked = 0;

  const watching = () => location.pathname === "/watch";

  const keep = () => chrome.storage?.local.set({ [KEY]: { on, widened } }).catch(() => {});

  function show() {
    const fill = on && watching() && Boolean(page());
    // Early on, the player does not answer yet, so wait() tries again.
    if (fill && !page().hasAttribute("theater") && sizeButton() && Date.now() - clicked > 1500) {
      clicked = Date.now();
      sizeButton().click();
      widened = true;
      keep();
    }
    root.classList.toggle("reefora-fill", fill);
    if (button) {
      const name = fill ? "Leave window view" : "Fill the window";
      button.title = name;
      button.setAttribute("aria-label", name);
      button.setAttribute("aria-pressed", String(fill));
    }
    if (fill !== shown) {
      shown = fill;
      if (fill) scrollTo(0, 0);
      // The player measures itself again.
      requestAnimationFrame(() => dispatchEvent(new Event("resize")));
    }
  }

  function set(value) {
    on = value;
    show();
    if (on) wait();
    if (!on && widened) {
      widened = false;
      if (page()?.hasAttribute("theater")) sizeButton()?.click();
    }
    keep();
  }

  function place() {
    const full = document.querySelector("#movie_player .ytp-fullscreen-button");
    if (!full || !watching() || !page()) return;
    if (!button) {
      button = document.createElement("button");
      button.type = "button";
      button.className = "ytp-button reefora-fill-button";
      button.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="M2 8.5h20"/><rect x="5.5" y="11.5" width="13" height="5.5" fill="currentColor" stroke="none"/></svg>`;
      button.addEventListener("click", e => {
        e.stopPropagation();
        set(!on);
      });
    }
    if (button.nextElementSibling !== full) full.before(button);
    show();
  }

  // The player appears some time after the page, and once for all videos.
  let waiting = 0;
  function wait() {
    clearInterval(waiting);
    let left = 240;
    const look = () => {
      place();
      if (!watching() || !left-- || (button?.isConnected && (!on || page()?.hasAttribute("theater")))) clearInterval(waiting);
    };
    waiting = setInterval(look, 500);
    look();
  }

  addEventListener("scroll", () => root.classList.toggle("reefora-scrolled", scrollY > 40), { passive: true });
  addEventListener("keydown", e => {
    if (e.key !== "Escape" || !shown || document.fullscreenElement) return;
    if (e.target.closest?.("input, textarea, [contenteditable], [role=dialog]")) return;
    set(false);
  });
  document.addEventListener("yt-navigate-finish", () => {
    show();
    wait();
  });
  chrome.storage.local.get(KEY).then(saved => {
    ({ on = false, widened = false } = saved[KEY] ?? {});
    wait();
  });
})();
