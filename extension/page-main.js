// SPDX-License-Identifier: GPL-3.0-only
// Runs with the page's own scripts. Talks to page.js with events; a page that
// fakes them only changes itself.
(() => {
  // YouTube's player loads nothing for a position it was not told about.
  document.addEventListener("astra-seek", e => {
    const player = document.getElementById("movie_player");
    if (typeof player?.seekTo === "function") {
      player.seekTo(Number(e.detail), true);
      e.preventDefault();
    }
  });

  // Push messages. Helium has no push service of its own, so subscriptions go
  // to Reefora's helper, for the websites the user picked in the Shields panel.
  if (!isSecureContext || self !== top || !self.PushManager || !self.ServiceWorkerRegistration) return;
  const proto = PushManager.prototype;
  const waiting = new Map();
  let last = 0;
  document.addEventListener("astra-push-reply", e => {
    const { id, reply } = JSON.parse(e.detail);
    waiting.get(id)?.(reply);
    waiting.delete(id);
  });
  const ask = request =>
    new Promise(resolve => {
      const id = ++last;
      waiting.set(id, resolve);
      document.dispatchEvent(new CustomEvent("astra-push", { detail: JSON.stringify({ id, ...request }) }));
    });
  const decode = text =>
    Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0)).buffer;
  const encode = data => {
    if (typeof data === "string") return data.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    const bytes = ArrayBuffer.isView(data)
      ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
      : new Uint8Array(data);
    return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  };
  const wrap = site =>
    Object.create(PushSubscription.prototype, {
      endpoint: { value: site.endpoint, enumerable: true },
      expirationTime: { value: null, enumerable: true },
      options: {
        value: { userVisibleOnly: true, applicationServerKey: site.key ? decode(site.key) : null },
        enumerable: true,
      },
      getKey: { value: name => (name === "p256dh" || name === "auth" ? decode(site[name]) : null) },
      toJSON: {
        value: () => ({ endpoint: site.endpoint, expirationTime: null, keys: { p256dh: site.p256dh, auth: site.auth } }),
      },
      unsubscribe: { value: async () => Boolean((await ask({ cmd: "unsubscribe" })).ok) },
    });
  const { subscribe, getSubscription, permissionState } = proto;
  proto.subscribe = async function (options) {
    const reply = await ask({ cmd: "subscribe", key: options?.applicationServerKey ? encode(options.applicationServerKey) : "" });
    if (reply.off) return subscribe.call(this, options);
    if (!reply.ok) throw new DOMException(`Registration failed - ${reply.error}`, "AbortError");
    return wrap(reply.site);
  };
  proto.getSubscription = async function () {
    const reply = await ask({ cmd: "subscription" });
    if (reply.off) return getSubscription.call(this);
    return reply.site ? wrap(reply.site) : null;
  };
  proto.permissionState = async function (options) {
    const reply = await ask({ cmd: "subscription" });
    if (reply.off) return permissionState.call(this, options);
    return { granted: "granted", denied: "denied" }[Notification.permission] ?? "prompt";
  };
})();
