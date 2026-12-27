/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/* Keeps YouTube's player from showing ads. Runs in the page itself, before the
 * page's own scripts, on youtube.com and youtube-nocookie.com only.
 *
 * The player reads its ads from the same answer as the video. So the ad fields
 * are removed from that answer, wherever the page gets it from: the variable in
 * the HTML, JSON.parse() or Response.json(). An ad that still starts is muted
 * and skipped. Both browsers use this file; keep the copies the same. */
(() => {
  "use strict";
  if (!/(^|\.)youtube(-nocookie)?\.com$/.test(location.hostname)) {
    return;
  }

  const AD_FIELDS = ["adPlacements", "adSlots", "playerAds", "adBreakHeartbeatParams"];
  const clean = value => {
    try {
      const answers = Array.isArray(value) ? value : [value];
      for (const answer of answers) {
        for (const part of [answer, answer?.playerResponse, answer?.response]) {
          if (part && typeof part === "object") {
            for (const field of AD_FIELDS) {
              if (field in part) {
                delete part[field];
              }
            }
          }
        }
      }
    } catch {
      // A frozen or unusual object: leave it as it is.
    }
    return value;
  };

  const { apply } = Reflect;
  const wrap = (owner, name, after) => {
    const original = owner[name];
    // A proxy looks like the original function to the page.
    owner[name] = new Proxy(original, {
      apply: (target, self, args) => after(apply(target, self, args)),
    });
  };
  wrap(JSON, "parse", clean);
  wrap(Response.prototype, "json", promise => promise.then(clean));

  for (const name of ["ytInitialPlayerResponse", "playerResponse"]) {
    let current = clean(window[name]);
    try {
      Object.defineProperty(window, name, {
        configurable: true,
        enumerable: true,
        get: () => current,
        set: value => {
          current = clean(value);
        },
      });
    } catch {
      // Already defined by the page in a way that cannot be changed.
    }
  }

  // The second line of defence, for an ad that comes some other way.
  const SKIP = ".ytp-ad-skip-button, .ytp-ad-skip-button-modern, .ytp-skip-ad-button";
  let muted = null;
  const skip = () => {
    const player = document.querySelector(".html5-video-player");
    const video = player?.querySelector("video");
    if (!video) {
      return;
    }
    if (player.classList.contains("ad-showing")) {
      if (muted === null) {
        muted = video.muted;
        video.muted = true;
      }
      if (Number.isFinite(video.duration) && video.currentTime < video.duration - 0.2) {
        video.currentTime = video.duration - 0.1;
      }
      player.querySelector(SKIP)?.click();
    } else if (muted !== null) {
      video.muted = muted;
      muted = null;
    }
  };

  const HIDE = `
    #masthead-ad, #player-ads, ytd-ad-slot-renderer, ytd-in-feed-ad-layout-renderer,
    ytd-promoted-sparkles-web-renderer, ytd-display-ad-renderer, ytd-banner-promo-renderer,
    ytd-player-legacy-desktop-watch-ads-renderer, ytm-promoted-sparkles-web-renderer,
    ytd-rich-item-renderer:has(> #content > ytd-ad-slot-renderer),
    ytd-engagement-panel-section-list-renderer[target-id="engagement-panel-ads"],
    .ytp-ad-overlay-container, .ytp-ad-message-container { display: none !important; }`;
  const start = () => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(HIDE);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    new MutationObserver(skip).observe(document.documentElement, {
      attributeFilter: ["class"],
      subtree: true,
      childList: false,
    });
    // Class changes come once per ad; its length is known a little later.
    document.addEventListener("durationchange", skip, true);
    document.addEventListener("timeupdate", skip, true);
  };
  if (document.documentElement) {
    start();
  } else {
    document.addEventListener("readystatechange", start, { once: true });
  }
})();
