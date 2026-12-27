// Tests for the block lists, the shields and the YouTube script.
// Run: node --test tests/shields.test.mjs
// ASTRA_SRC may point to another source tree.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import vm from "node:vm";

const SRC = process.env.ASTRA_SRC || `${homedir()}/astra-build/src`;
const DIR = join(SRC, "browser/components/astra");
const load = name => import(pathToFileURL(join(DIR, name)));

globalThis.Services ??= {
  startup: { getStartupInfo: () => ({ firstPaint: new Date() }) },
};
globalThis.ChromeUtils = { defineESModuleGetters() {}, generateQI: () => null };
globalThis.Ci = { nsIWebProgressListener: { STATE_BLOCKED_TRACKING_CONTENT: 0x1000 } };
globalThis.Components = { ID: id => id };

const { listVersion, versionTime, isUpdateDue } = await load("AstraBlockLists.sys.mjs");
const { countBlocked } = await load("AstraShields.sys.mjs");
const bytes = text => new TextEncoder().encode(text);
const DAY = 24 * 60 * 60 * 1000;

test("only a real list has a version", () => {
  assert.equal(listVersion(bytes("[Adblock Plus 2.0]\n! Version: 202612231232\n")), 202612231232);
  assert.equal(listVersion(bytes("<html>! Version: 202612231232\n")), 0);
  assert.equal(listVersion(bytes("[Adblock Plus 2.0]\n! Title: x\n")), 0);
});

test("the shipped lists are lists", async () => {
  for (const name of ["easylist", "easyprivacy"]) {
    const list = await readFile(join(DIR, `content/blocklists/${name}.txt`));
    assert.ok(versionTime(listVersion(list)) > Date.UTC(2026, 11, 1), name);
  }
});

test("versions are UTC times", () => {
  assert.equal(versionTime(202612231232), Date.UTC(2026, 11, 23, 12, 32));
  assert.equal(versionTime(0), 0);
});

test("updates are due after four days, and retried after six hours", () => {
  const now = Date.UTC(2027, 0, 10);
  const due = times => isUpdateDue({ now, listTime: 0, lastUpdate: 0, lastTry: 0, ...times });
  assert.ok(due({}));
  assert.ok(!due({ listTime: now - 3 * DAY }));
  assert.ok(due({ listTime: now - 5 * DAY }));
  assert.ok(!due({ lastUpdate: now - 3 * DAY }));
  assert.ok(!due({ lastTry: now - DAY / 6 }));
  assert.ok(due({ lastTry: now - DAY / 3 }));
  // The clock was wrong before.
  assert.ok(due({ lastUpdate: now + 100 * DAY, lastTry: now + 100 * DAY }));
});

test("blocked hosts are counted once each", () => {
  const log = { "https://a": [[0x1000, true, 5], [0x1000, true, 1]], "https://b": [[0x2000, true, 1]], "https://c": [[0x1000, false, 1]] }; // prettier-ignore
  assert.equal(countBlocked(JSON.stringify(log)), 1);
});

function youtube(hostname) {
  const page = vm.createContext({ location: { hostname }, document: { documentElement: null, addEventListener() {} } });
  vm.runInContext("var window = globalThis; class Response { constructor(t) { this.t = t; } async json() { return (0, eval)('(' + this.t + ')'); } }", page);
  return page;
}
const script = await readFile(join(DIR, "content/youtube-ads.js"), "utf8");

test("YouTube's ad fields are removed everywhere, and nothing else", async () => {
  const page = youtube("www.youtube.com");
  vm.runInContext(script, page);
  const run = code => vm.runInContext(code, page);
  assert.equal(run(`JSON.stringify(JSON.parse('{"adPlacements":[1],"videoDetails":{"adSlots":1}}'))`), '{"videoDetails":{"adSlots":1}}');
  assert.equal(run(`JSON.stringify(JSON.parse('[{"playerResponse":{"playerAds":[1],"x":2}}]'))`), '[{"playerResponse":{"x":2}}]');
  assert.equal(run("var ytInitialPlayerResponse = {adSlots: [], a: 1}; JSON.stringify(ytInitialPlayerResponse)"), '{"a":1}');
  assert.equal(await run(`new Response('{adPlacements:[1],b:2}').json().then(JSON.stringify)`), '{"b":2}');
  assert.equal(run("JSON.parse('null')"), null);
  assert.throws(() => run("JSON.parse('{')"), { name: "SyntaxError" });
  assert.equal(run("JSON.parse('[1,2]', (k, v) => (k === '0' ? 5 : v))[0]"), 5);
});

test("other sites are left alone", () => {
  for (const host of ["example.com", "notyoutube.com", "youtube.com.evil.test"]) {
    const page = youtube(host);
    vm.runInContext(script, page);
    assert.equal(vm.runInContext(`JSON.stringify(JSON.parse('{"adSlots":1}'))`, page), '{"adSlots":1}', host);
  }
});

test("both browsers use the same YouTube script", async () => {
  const shared = new URL("../shared/youtube-ads.js", import.meta.url);
  assert.equal(script, await readFile(shared, "utf8"));
});
