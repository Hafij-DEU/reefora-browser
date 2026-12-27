// SPDX-License-Identifier: GPL-3.0-only
// A small button on the video under the mouse, for picture-in-picture.
(() => {
  const MIN_WIDTH = 240;
  const MIN_HEIGHT = 135;
  const HIDE_AFTER_MS = 2500;
  const LOOK_EVERY_MS = 100;
  const videos = document.getElementsByTagName("video");
  let box = null;
  let button = null;
  let video = null;
  let timer = 0;
  let looked = 0;

  function build() {
    box = document.createElement("div");
    const root = box.attachShadow({ mode: "closed" });
    root.innerHTML = `<style>
      :host { all: initial; position: fixed; z-index: 2147483647; }
      button { display: grid; place-items: center; width: 44px; height: 32px; padding: 0; color: #fff; background: #1c1d29d9; border: 1px solid #ffffff3d; border-radius: 10px; cursor: pointer; }
      button:hover { background: #4b58d8; }
      button:focus-visible { outline: 2px solid #a9b3ff; outline-offset: 2px; }
      svg { width: 22px; height: 22px; }
    </style><button type="button"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M10 19H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v3"/><rect x="13" y="13" width="8" height="6" rx="1" fill="currentColor"/></svg></button>`;
    button = root.querySelector("button");
    button.title = "Picture-in-picture (Alt+P)";
    button.setAttribute("aria-label", "Picture-in-picture");
    button.onclick = e => e.isTrusted && toggle();
    // The page below must not take the click as its own, and pause the video.
    for (const type of ["pointerdown", "pointerup", "mousedown", "mouseup", "click", "dblclick"]) {
      box.addEventListener(type, e => e.stopPropagation());
    }
  }

  async function toggle() {
    try {
      if (document.pictureInPictureElement === video) {
        await document.exitPictureInPicture();
      } else {
        video.disablePictureInPicture = false;
        await video.requestPictureInPicture();
      }
    } catch {
      // The video went away, or has no picture yet.
    }
    hide();
  }

  function hide() {
    clearTimeout(timer);
    box?.remove();
    video = null;
  }

  const suits = v =>
    v.readyState > 0 &&
    v.videoWidth > 0 &&
    // A moving background, not a video to watch
    !(v.loop && v.muted && !v.controls);

  function under(x, y) {
    for (const v of videos) {
      const r = v.getBoundingClientRect();
      if (r.width >= MIN_WIDTH && r.height >= MIN_HEIGHT && x >= r.left && x <= r.right && y >= r.top && y <= r.bottom && suits(v)) {
        return [v, r];
      }
    }
    return null;
  }

  document.addEventListener("pointermove", e => {
    if (!videos.length || e.pointerType === "touch") return;
    const now = performance.now();
    if (now - looked < LOOK_EVERY_MS) return;
    looked = now;
    if (e.target === box && video?.isConnected) {
      clearTimeout(timer);
      timer = setTimeout(hide, HIDE_AFTER_MS);
      return;
    }
    const found = document.fullscreenElement ? null : under(e.clientX, e.clientY);
    if (!found) {
      if (video) hide();
      return;
    }
    if (!box) build();
    const [v, r] = found;
    video = v;
    const left = Math.max(r.left, 0);
    const right = Math.min(r.right, innerWidth);
    box.style.left = `${Math.round((left + right) / 2 - 22)}px`;
    box.style.top = `${Math.round(Math.max(r.top, 0) + 10)}px`;
    if (!box.isConnected) document.documentElement.append(box);
    clearTimeout(timer);
    timer = setTimeout(hide, HIDE_AFTER_MS);
  }, { capture: true, passive: true });
  document.addEventListener("scroll", () => video && hide(), { capture: true, passive: true });
  document.documentElement?.addEventListener("pointerleave", () => video && hide());
})();
