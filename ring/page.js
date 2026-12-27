// SPDX-License-Identifier: GPL-3.0-only
// Runs inside WhatsApp's page in the small WhatsApp that has no window. Nobody
// looks at that page, and it cannot show anything, so its notifications go to
// Reefora's service.
(() => {
  try {
    if (location.hash === "#astra") sessionStorage.setItem("astraHidden", "1");
    if (!sessionStorage.getItem("astraHidden")) return; // The window to sign in.
  } catch {
    return;
  }
  const send = message => document.dispatchEvent(new CustomEvent("astra-ring", { detail: JSON.stringify(message) }));
  const getter = (name, value) => Object.defineProperty(Document.prototype, name, { get: () => value, configurable: true });
  getter("hidden", true);
  getter("visibilityState", "hidden");
  Document.prototype.hasFocus = () => false;

  const shown = new Map();
  let count = 0;
  const show = (title, options = {}) => {
    const tag = String(options.tag || `astra-${++count}`);
    const item = { title, tag, body: options.body ?? "", data: options.data ?? null, close: () => shown.delete(tag) && send({ cmd: "ring-close", tag }) };
    shown.delete(tag);
    shown.set(tag, item);
    if (shown.size > 50) shown.delete(shown.keys().next().value);
    send({ cmd: "ring-show", tag, title: String(title), body: String(item.body), sticky: Boolean(options.requireInteraction) });
    return item;
  };
  class HiddenNotification extends EventTarget {
    static permission = "granted";
    static maxActions = 2;
    static async requestPermission(callback) {
      callback?.("granted");
      return "granted";
    }
    #item;
    constructor(title, options) {
      super();
      this.#item = show(title, options);
      Object.assign(this, { title, tag: this.#item.tag, body: this.#item.body, data: this.#item.data });
      setTimeout(() => this.#tell("show"));
    }
    #tell(type) {
      const event = new Event(type);
      this.dispatchEvent(event);
      this[`on${type}`]?.(event);
    }
    close() {
      this.#item.close();
      this.#tell("close");
    }
  }
  window.Notification = HiddenNotification;
  ServiceWorkerRegistration.prototype.showNotification = async (title, options) => void show(title, options);
  ServiceWorkerRegistration.prototype.getNotifications = async ({ tag } = {}) => [...shown.values()].filter(n => !tag || n.tag === tag);
})();
