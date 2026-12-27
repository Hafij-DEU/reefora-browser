// Tests for browser/components/astra/AstraWhatsNew.sys.mjs and changelog.json.
// Run: node --test tests/whatsnew.test.mjs
// ASTRA_SRC may point to another source tree.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { test, beforeEach } from "node:test";
import { pathToFileURL } from "node:url";

const SRC = process.env.ASTRA_SRC || `${homedir()}/astra-build/src`;
const DIR = join(SRC, "browser/components/astra");
const PAGE = "about:whatsnew-astra";
const DAY = 24 * 60 * 60 * 1000;

const changelog = JSON.parse(
  await readFile(join(DIR, "content/changelog.json"), "utf8")
);

let prefs, win, windowOptions, willRestore;

globalThis.ChromeUtils = {
  defineESModuleGetters(lazy, modules) {
    assert.ok(modules.BrowserWindowTracker && modules.SessionStartup);
    lazy.BrowserWindowTracker = {
      getTopWindow(options) {
        windowOptions = options;
        return win;
      },
    };
    lazy.SessionStartup = { willRestore: () => willRestore };
  },
};
globalThis.Cu = { isInAutomation: false };
globalThis.Services = {
  prefs: {
    getStringPref: (name, fallback) => prefs.get(name) ?? fallback,
    setStringPref: (name, value) => prefs.set(name, value),
  },
};
globalThis.fetch = async url => {
  assert.equal(url, "chrome://browser/content/astra/changelog.json");
  return { json: async () => structuredClone(changelog) };
};

const { AstraWhatsNew, planLaunch, shouldShowNewTags, releasesToShow } =
  await import(pathToFileURL(join(DIR, "AstraWhatsNew.sys.mjs")));

function makeWindow({
  startupURI = "about:home",
  spec = "about:home",
  typed = null,
  kiosk = false,
  homepage = "about:home",
  tabs = [],
} = {}) {
  let opened = [];
  return {
    opened,
    BrowserHandler: { kiosk, defaultArgs: homepage },
    isBlankPageURL: url =>
      ["about:blank", "about:home", "about:newtab"].includes(url),
    gBrowserInit: { uriToLoadPromise: startupURI },
    gBrowser: {
      selectedTab: null,
      selectedBrowser: { userTypedValue: typed, currentURI: { spec } },
      tabs: tabs.map(s => ({ linkedBrowser: { currentURI: { spec: s } } })),
      addTrustedTab: (url, options) => opened.push([url, options]),
    },
  };
}

beforeEach(() => {
  prefs = new Map();
  win = makeWindow();
  willRestore = false;
});

const VERSION = changelog.releases[0].version;
const launch = (overrides = {}) =>
  planLaunch({
    currentVersion: "1.1.0",
    lastVersion: "1.0.0",
    kiosk: false,
    hasNormalWindow: true,
    userHasPage: false,
    ...overrides,
  });

test("planLaunch opens only after a version change", () => {
  assert.deepEqual(launch(), { open: true, inBackground: false });
  assert.equal(launch({ lastVersion: "" }).open, true);
  assert.equal(launch({ lastVersion: "1.1.0" }).open, false);
  assert.equal(launch({ kiosk: true }).open, false);
  assert.equal(launch({ hasNormalWindow: false }).open, false);
  assert.deepEqual(launch({ userHasPage: true }), {
    open: true,
    inBackground: true,
  });
});

test("NEW tags last less than 3 days", () => {
  let now = 1_800_000_000_000;
  let show = (age, extra = {}) =>
    shouldShowNewTags({
      currentVersion: "1.0.0",
      seenVersion: "1.0.0",
      firstSeen: String(now - age),
      now,
      ...extra,
    });
  assert.equal(show(0), true);
  assert.equal(show(3 * DAY - 1), true);
  assert.equal(show(3 * DAY), false);
  assert.equal(show(30 * DAY), false);
  assert.equal(show(0, { firstSeen: "" }), false);
  assert.equal(show(0, { firstSeen: "junk" }), false);
  assert.equal(show(-400 * DAY), false, "clock was in the future");
  assert.equal(show(30 * DAY, { seenVersion: "0.9.0" }), true);
});

test("releasesToShow keeps 4 and tags only the latest", () => {
  let all = ["5", "4", "3", "2", "1"].map(version => ({
    version,
    changes: [{ type: "new", text: version }],
  }));
  let shown = releasesToShow(all, true);
  assert.deepEqual(shown.map(r => r.version), ["5", "4", "3", "2"]);
  assert.deepEqual(shown.map(r => r.isLatest), [true, false, false, false]);
  assert.deepEqual(shown.map(r => r.changes[0].isNew), [
    true,
    false,
    false,
    false,
  ]);
  assert.ok(releasesToShow(all, false).every(r => !r.changes[0].isNew));
  assert.equal(all[0].isLatest, undefined, "input is not changed");
});

test("first launch opens the page once and stores the version", async () => {
  let before = Date.now();
  await AstraWhatsNew.maybeOpen();
  assert.deepEqual(win.opened, [[PAGE, { inBackground: false }]]);
  assert.deepEqual(windowOptions, { private: false });
  assert.equal(prefs.get("astra.whatsnew.lastVersion"), VERSION);
  assert.equal(prefs.get("astra.whatsnew.seenVersion"), VERSION);
  let firstSeen = prefs.get("astra.whatsnew.firstSeen");
  assert.ok(Number(firstSeen) >= before);

  await AstraWhatsNew.maybeOpen();
  assert.equal(win.opened.length, 1);
  assert.equal(prefs.get("astra.whatsnew.firstSeen"), firstSeen);
});

test("a page of the user keeps the focus", async () => {
  let cases = {
    "URL on the command line": { startupURI: "https://a.test/" },
    "several URLs": { startupURI: ["https://a.test/", "https://b.test/"] },
    "still loading": { typed: "https://a.test/" },
    "tab opened by another program": { spec: "https://a.test/" },
  };
  for (let [name, options] of Object.entries(cases)) {
    prefs.clear();
    win = makeWindow(options);
    await AstraWhatsNew.maybeOpen();
    assert.deepEqual(win.opened, [[PAGE, { inBackground: true }]], name);
  }
});

test("own homepage and restored sessions open in the foreground", async () => {
  let homepage = "https://a.test/|https://b.test/";
  win = makeWindow({ homepage, startupURI: homepage, spec: "https://a.test/" });
  await AstraWhatsNew.maybeOpen();
  assert.equal(win.opened[0][1].inBackground, false);

  prefs.clear();
  willRestore = true;
  win = makeWindow({
    startupURI: Promise.resolve(null),
    spec: "https://restored.test/",
  });
  await AstraWhatsNew.maybeOpen();
  assert.equal(win.opened[0][1].inBackground, false);
});

test("an already open page is reused", async () => {
  win = makeWindow({ tabs: ["about:home", PAGE] });
  await AstraWhatsNew.maybeOpen();
  assert.equal(win.opened.length, 0);
  assert.equal(win.gBrowser.selectedTab, win.gBrowser.tabs[1]);
});

test("kiosk and missing windows open nothing, but the NEW tags expire", async () => {
  for (let blocked of [makeWindow({ kiosk: true }), null]) {
    prefs.clear();
    win = blocked;
    await AstraWhatsNew.maybeOpen();
    assert.equal(win?.opened.length ?? 0, 0);
    assert.equal(prefs.has("astra.whatsnew.lastVersion"), false);
    assert.equal(prefs.get("astra.whatsnew.seenVersion"), VERSION);

    let old = String(Date.now() - 4 * DAY);
    prefs.set("astra.whatsnew.firstSeen", old);
    await AstraWhatsNew.maybeOpen();
    assert.equal(prefs.get("astra.whatsnew.firstSeen"), old, "set only once");
    let { releases } = await AstraWhatsNew.getPageData();
    assert.ok(releases[0].changes.every(change => !change.isNew));
  }

  // The page still opens at the first chance.
  win = makeWindow();
  await AstraWhatsNew.maybeOpen();
  assert.equal(win.opened.length, 1);
});

test("changelog.json is valid", async () => {
  let { releases } = changelog;
  assert.ok(releases.length >= 1);
  for (let { version, date, changes } of releases) {
    assert.match(version, /^\d+\.\d+\.\d+$/);
    assert.match(date, /^\d{4}-\d\d-\d\d$/);
    assert.ok(!Number.isNaN(Date.parse(date)));
    assert.ok(changes.length);
    for (let { type, text } of changes) {
      assert.ok(["new", "improved", "fixed", "removed"].includes(type), type);
      assert.ok(text.trim());
    }
  }
  let versions = releases.map(r => r.version);
  let sorted = versions.toSorted((a, b) =>
    b.localeCompare(a, "en", { numeric: true })
  );
  assert.deepEqual(versions, sorted, "newest first");
  assert.equal(new Set(versions).size, versions.length);

  let data = await AstraWhatsNew.getPageData();
  assert.equal(data.version, versions[0]);
});
