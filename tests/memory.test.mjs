// Runs browser/components/astra/AstraMemory.sys.mjs against a small imitation
// of the browser and of /proc and /sys. The real thing: runtime_check.py.
// Run: node --test tests/memory.test.mjs
// ASTRA_SRC may point to another source tree.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { test, beforeEach } from "node:test";
import { pathToFileURL } from "node:url";

const SRC = process.env.ASTRA_SRC || `${homedir()}/astra-build/src`;
const DIR = join(SRC, "browser/components/astra");
const MB = 1024 * 1024;
const MIN = 60 * 1000;
const SCOPE = "/sys/fs/cgroup/app.slice/astra.scope";

const realNow = Date.now;
let processes, tabs, zram, awakeMs, dirs, extraWindows, onReclaim;

const lazyModules = {
  PrivateBrowsingUtils: { isWindowPrivate: win => win.isPrivate },
  webrtcUI: { browserHasStreams: () => false },
  // The timeouts are real, only shorter.
  setTimeout: (fn, ms, ...args) => setTimeout(fn, ms / 100, ...args),
  clearTimeout,
};
globalThis.testXPCOMUtils = {
  defineLazyPreferenceGetter: (object, name, pref, fallback) =>
    (object[name] = fallback),
};
globalThis.Ci = { nsIDOMProcessParent: {} };
globalThis.ChromeUtils = {
  defineESModuleGetters: (lazy, modules) => {
    for (const name of Object.keys(modules)) {
      lazy[name] = lazyModules[name];
    }
  },
  registerWindowActor() {},
  awakeNow: () => awakeMs,
  getAllDOMProcesses: () =>
    [...processes].map(([osPid, p]) => ({
      childID: osPid,
      osPid,
      remoteType: p.type,
    })),
  requestProcInfo: async () => ({
    pid: 1,
    children: [...processes.keys()].map(pid => ({
      pid,
      windows: [
        ...tabs
          .filter(t => t.pid == pid && t.loaded)
          .map(t => ({ outerWindowId: t.id })),
        ...extraWindows.filter(w => w.pid == pid),
      ],
    })),
  }),
};
globalThis.Services = {
  obs: { addObserver() {} },
  env: { get: () => SCOPE },
  sysinfo: { getProperty: () => 16384 * MB },
  wm: { getEnumerator: () => [{ closed: false, gBrowser: { tabs } }] },
};
globalThis.IOUtils = {
  async read(path) {
    const [, pid] = /^\/proc\/(\d+)\/status$/.exec(path) ?? [];
    const [, group] = /\/content-(\d+)\/memory\.stat$/.exec(path) ?? [];
    let text;
    if (pid) {
      const p = processes.get(Number(pid)) ?? { resident: 50 * MB, swapped: 0 };
      text = `RssAnon: ${p.resident / 1024} kB\nVmSwap: ${p.swapped / 1024} kB\n`;
    } else if (group) {
      text = `anon ${processes.get(Number(group)).resident}\n`;
    } else if (path == "/proc/self/cgroup") {
      text = "0::/app.slice/astra.scope/main\n";
    } else if (path == `${SCOPE}/cgroup.subtree_control`) {
      text = "memory\n";
    } else if (path == "/proc/swaps") {
      text = `Filename Type Size Used Priority\n/dev/zram0 partition ${zram.size / 1024} ${zram.used / 1024} 100\n`;
    } else if (path == "/sys/block/zram0/mm_stat") {
      text = `${1000 * MB} 0 ${250 * MB} 0`;
    } else {
      throw new Error(`no ${path}`);
    }
    return new TextEncoder().encode(text);
  },
  getChildren: async () => [...dirs],
  remove: async path => dirs.delete(path),
  makeDirectory: async path => dirs.add(path),
  writeUTF8: async () => {},
};
globalThis.ChromeWorker = class {
  postMessage({ id, path, text }) {
    const p = processes.get(Number(/content-(\d+)/.exec(path)[1]));
    const bytes = Math.min(parseInt(text), p.resident);
    p.resident -= bytes;
    p.swapped += bytes;
    onReclaim?.();
    setTimeout(() => this.onmessage({ data: { id, result: "ok" } }));
  }
  terminate() {}
};

const source = (await readFile(join(DIR, "AstraMemory.sys.mjs"), "utf8"))
  .replace(
    /^import \{ XPCOMUtils \}.*$/m,
    "const XPCOMUtils = globalThis.testXPCOMUtils;"
  )
  .replace(
    "resource:///modules/AstraMemoryPolicy.sys.mjs",
    pathToFileURL(join(DIR, "AstraMemoryPolicy.sys.mjs")).href
  );
let copies = 0;

/** A fresh copy of the module that has just been started. */
async function start() {
  const { AstraMemory } = await import(
    `data:text/javascript,${encodeURIComponent(`${source}\n// ${copies++}`)}`
  );
  AstraMemory._scheduleTick = () => {};
  AstraMemory.init();
  await AstraMemory._cgroupReady;
  await new Promise(resolve => setTimeout(resolve, 5));
  AstraMemory._allTabFacts();
  return AstraMemory;
}

let nextId = 1;

class Tab extends EventTarget {
  id = nextId++;
  attributes = new Map();
  label = "Secret title";
  loaded = true;
  selected = false;
  permitUnload = async () => true;
  flush = async () => {};
  evicted = () => {};

  constructor(pid, props) {
    super();
    Object.assign(this, { pid, lastAccessed: Date.now() - 30 * MIN }, props);
    const windowGlobal = {
      osPid: pid,
      outerWindowId: this.id,
      hasActivePeerConnections: () => false,
      permitUnload: action => {
        assert.equal(action, "dontUnload");
        return this.permitUnload();
      },
      getActor: () => ({
        sendQuery: async question => question != "HoldsTypedText",
      }),
    };
    const context = {
      isActive: false,
      currentWindowGlobal: windowGlobal,
      sessionHistory: { evictAllDocumentViewers: () => this.evicted() },
      getAllBrowsingContextsInSubtree: () => [context],
    };
    this.browser = {
      browsingContext: context,
      remoteType: processes.get(pid).type,
    };
    this.documentGlobal = {
      isPrivate: !!props.isPrivate,
      gBrowser: {
        prepareDiscardBrowser: () => this.flush(),
        discardBrowser: () => {
          this.loaded = false;
          return true;
        },
      },
    };
  }

  get linkedPanel() {
    return this.loaded ? "panel" : "";
  }
  get linkedBrowser() {
    assert.ok(this.loaded, "must not touch the browser of an unloaded tab");
    return this.browser;
  }
  get mark() {
    return this.getAttribute("astra-state");
  }
  updateLastUnloadedByTabUnloader() {}
  hasAttribute(name) {
    return this.attributes.has(name);
  }
  getAttribute(name) {
    return this.attributes.get(name) ?? null;
  }
  setAttribute(name, value) {
    this.attributes.set(name, value);
  }
  removeAttribute(name) {
    this.attributes.delete(name);
  }
}

/** Opens a tab in a process of its own. */
function open(resident = 200 * MB, props = {}) {
  const pid = 100 + processes.size;
  const type = "webIsolated=https://a.test";
  processes.set(pid, { type, resident, swapped: 0 });
  const tab = new Tab(pid, props);
  tabs.push(tab);
  return tab;
}

/** Lets time pass, with the computer awake or asleep. */
function advance(ms, asleep = false) {
  const before = Date.now;
  Date.now = () => before() + ms;
  awakeMs += asleep ? 0 : ms;
}

beforeEach(() => {
  Date.now = realNow;
  processes = new Map();
  tabs = [];
  dirs = new Set();
  extraWindows = [];
  zram = { size: 8192 * MB, used: 0 };
  awakeMs = 1000;
  onReclaim = null;
});

const statusOf = async (memory, tab) =>
  (await memory.getStatus()).tabs[tabs.indexOf(tab)];

test("compresses idle tabs and marks them until they are used", async () => {
  const idle = open();
  const selected = open(200 * MB, { selected: true });
  const memory = await start();
  let markWhenNotified;
  memory.addListener(() => (markWhenNotified = idle.mark));
  const { processes: count, freedBytes } = await memory.compressNow();
  assert.equal(count, 1);
  assert.ok(freedBytes > 140 * MB && freedBytes < 200 * MB, String(freedBytes));
  assert.equal(markWhenNotified, "compressed");
  assert.equal(selected.mark, null);
  assert.equal((await statusOf(memory, idle)).state, "compressed");

  idle.dispatchEvent(new Event("TabSelect"));
  assert.equal(idle.mark, null);

  await memory._updateMarks();
  assert.equal(idle.mark, "compressed");
  Object.assign(processes.get(idle.pid), { resident: 200 * MB, swapped: 0 });
  await memory._updateMarks();
  assert.equal(idle.mark, null, "it grew back by itself");
});

test("a compression that a full zram cut short can be repeated", async () => {
  const tab = open(400 * MB);
  const memory = await start();
  onReclaim = () => (zram.used = zram.size);
  await memory.compressNow();
  assert.ok(processes.get(tab.pid).resident > 300 * MB);

  onReclaim = null;
  zram.used = 0;
  assert.equal(await memory.compressTab(memory._tabFacts(tab).id), true);
  assert.ok(processes.get(tab.pid).resident < 10 * MB);
});

test("a full zram still counts", async () => {
  const tab = open();
  const memory = await start();
  await memory.compressNow();
  const before = await memory.getStatus();
  zram.used = zram.size;
  const full = await memory.getStatus();
  assert.equal(full.compressionAvailable, false);
  assert.equal(full.totalBytes, before.totalBytes);
  assert.equal(full.savedBytes, before.savedBytes);
  assert.ok(full.savedBytes > 0 && full.zram);

  const [facts] = memory._allTabFacts();
  await memory._measure([facts]);
  const { swapped, resident } = processes.get(tab.pid);
  assert.equal(facts.freeableBytes, resident + swapped / 4);
});

test("drops pages kept for the back button, leaves sidebars alone", async () => {
  const back = open();
  const sidebar = open();
  extraWindows = [back, sidebar].map(({ pid }) => ({
    pid,
    outerWindowId: -pid,
  }));
  back.evicted = () =>
    (extraWindows = extraWindows.filter(w => w.pid != back.pid));
  const memory = await start();
  assert.equal((await memory.compressNow()).processes, 1);
  assert.equal(processes.get(sidebar.pid).swapped, 0);
  const { state, reason } = await statusOf(memory, sidebar);
  assert.equal(state, "idle");
  assert.match(reason, /sidebar/);
});

test("unloads a tab and marks it until it loads again", async () => {
  const tab = open();
  const memory = await start();
  assert.equal(await memory.unloadTab(memory._tabFacts(tab).id), true);
  assert.equal(tab.loaded, false);
  assert.equal(tab.mark, "unloaded");
  tab.dispatchEvent(new Event("TabBrowserInserted"));
  assert.equal(tab.mark, null);
});

test("silence is not consent, and does not block what comes next", async () => {
  const never = () => new Promise(() => {});
  const silent = open(200 * MB, { permitUnload: never });
  const refusing = open(200 * MB, { permitUnload: async () => false });
  const unsaved = open(200 * MB, { flush: never });
  const memory = await start();
  for (const tab of [silent, refusing, unsaved]) {
    assert.equal(await memory.unloadTab(memory._tabFacts(tab).id), false);
    assert.equal(tab.loaded, true);
  }
  assert.equal((await memory.compressNow()).processes, 3);
});

test("a tab loaded in the background counts as used", async () => {
  const tab = open(200 * MB, { loaded: false });
  const memory = await start();
  advance(30 * MIN);
  tab.loaded = true;
  assert.equal(memory._tabFacts(tab).idleMs, 0);
  advance(5 * MIN);
  assert.ok(memory._tabFacts(tab).idleMs >= 5 * MIN);
});

test("a sleep is not idle time, whenever it is noticed", async () => {
  const tab = open();
  const memory = await start();
  advance(2 * MIN);
  advance(8 * 60 * MIN, true);
  const { idleMs } = memory._tabFacts(tab);
  assert.ok(idleMs >= 2 * MIN && idleMs < 3 * MIN, String(idleMs));
});

test("removes what an earlier browser left in the scope", async () => {
  const tab = open();
  for (const name of ["main", "content-7", `content-${tab.pid}`]) {
    dirs.add(`${SCOPE}/${name}`);
  }
  await start();
  assert.deepEqual([...dirs].sort(), [
    `${SCOPE}/content-${tab.pid}`,
    `${SCOPE}/main`,
  ]);
});

test("titles of private tabs are not shown", async () => {
  open(200 * MB, { isPrivate: true });
  const memory = await start();
  const status = await memory.getStatus();
  assert.equal(status.tabs[0].title, "Private tab");
  assert.ok(!JSON.stringify(status).includes("Secret"));
});
