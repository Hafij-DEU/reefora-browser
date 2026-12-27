// SPDX-License-Identifier: GPL-3.0-only
// Video resume, and the way to the helper for push messages.
(() => {
  // Push messages

  document.addEventListener("astra-push", async e => {
    const { id, ...request } = JSON.parse(e.detail);
    let reply;
    try {
      reply = await chrome.runtime.sendMessage({ push: request });
    } catch (error) {
      reply = { ok: false, error: String(error) };
    }
    document.dispatchEvent(new CustomEvent("astra-push-reply", { detail: JSON.stringify({ id, reply }) }));
  });

  // Videos continue where they were left.

  const SAVE_EVERY_MS = 5000;
  /** Shorter videos, and the first and last seconds, are not worth it. */
  const MIN_DURATION_S = 60;
  const MARGIN_S = 10;
  /** A page's player may go back to the start while it sets itself up. */
  const INSIST_MS = 8000;
  const SEEK_EVERY_MS = 1000;
  let address = "";
  let ready = false;
  let lastSaved = 0;
  let seek = null;

  const worthIt = video =>
    video instanceof HTMLVideoElement &&
    Number.isFinite(video.duration) &&
    video.duration >= MIN_DURATION_S &&
    !video.loop &&
    // Protected video: such sites remember it, and break if others seek.
    !video.mediaKeys &&
    // Live on YouTube, which gives it a length nevertheless.
    !document.querySelector(".ytp-live, .ad-showing");

  let secret;
  async function save(time) {
    lastSaved = Date.now();
    secret ??= chrome.runtime.sendMessage({ isPrivate: true }).catch(() => false);
    if (await secret) return;
    chrome.storage?.local.set({ ["video:" + address]: { time, at: lastSaved } }).catch(() => {});
  }

  async function restore(video, url) {
    const key = "video:" + url;
    const time = (await chrome.storage.local.get(key))[key]?.time ?? 0;
    if (address !== url) return;
    if (
      time > MARGIN_S &&
      time < video.duration - MARGIN_S &&
      // Unless the site did it, or its address says where to start.
      video.currentTime < MARGIN_S &&
      !/[?&](t|start|time_continue)=/.test(url)
    ) {
      seek = { time, until: Date.now() + INSIST_MS, next: 0 };
      insist(video);
    }
    ready = true;
  }

  /** Whether the video had to be moved. */
  function insist(video) {
    if (!seek) return false;
    const now = Date.now();
    // Often it only starts with a click, and that is when players do it.
    if (video.paused) seek.until = now + INSIST_MS;
    if (now > seek.until) {
      seek = null;
      return false;
    }
    if (video.currentTime >= seek.time - 1) return false;
    if (now >= seek.next) {
      seek.next = now + SEEK_EVERY_MS;
      const event = new CustomEvent("astra-seek", { detail: seek.time, cancelable: true });
      if (document.dispatchEvent(event)) video.currentTime = seek.time;
    }
    return true;
  }

  function progress({ type, target: video }) {
    if (!worthIt(video)) return;
    const url = location.href.replace(/#.*/, "");
    if (url !== address) {
      // Also when the page changed its address by itself, as YouTube does.
      address = url;
      ready = false;
      seek = null;
      restore(video, url).catch(() => {});
    } else if (ready) {
      if (type === "ended") save(0);
      else if (!insist(video) && (type !== "timeupdate" || Date.now() - lastSaved > SAVE_EVERY_MS)) save(video.currentTime);
    }
  }
  for (const type of ["loadedmetadata", "playing", "timeupdate", "pause", "seeked", "ended"]) {
    document.addEventListener(type, progress, true);
  }
})();
