// Run: node --test policy.test.mjs
// ASTRA_SRC overrides the location of the browser source tree.
import assert from "node:assert/strict";
import { homedir } from "node:os";
import { test } from "node:test";
import { pathToFileURL } from "node:url";

const src = process.env.ASTRA_SRC ?? `${homedir()}/astra-build/src`;
const policy = await import(
  pathToFileURL(`${src}/browser/components/astra/AstraMemoryPolicy.sys.mjs`)
);

const MB = 1024 * 1024;
const MIN = 60 * 1000;
const NOW = 1_000_000 * MIN;

const tab = (props = {}) => ({
  id: 1,
  pids: [100],
  lastUsed: NOW - 10 * MIN,
  idleMs: 10 * MIN,
  selected: false,
  busy: "",
  unloaded: false,
  pinned: false,
  isPrivate: false,
  undiscardable: false,
  freeableBytes: 100 * MB,
  retryUnloadAt: 0,
  ...props,
});
const proc = (props = {}) => ({
  pid: 100,
  remoteType: "webIsolated=https://example.com",
  contained: true,
  record: null,
  ...props,
});

const SWAPS_HEADER = "Filename\tType\tSize\tUsed\tPriority\n";
const swaps = (...lines) => policy.parseSwaps(SWAPS_HEADER + lines.join("\n") + "\n");
const ZRAM = "/dev/zram0 partition\t20069672\t2967880\t100";
const DISK = "/swap.img file\t\t4194300\t\t0\t\t-1";

test("parses /proc/swaps", () => {
  assert.deepEqual(swaps(DISK, ZRAM), [
    { name: "/swap.img", size: 4194300 * 1024, used: 0, priority: -1 },
    { name: "/dev/zram0", size: 20069672 * 1024, used: 2967880 * 1024, priority: 100 },
  ]);
  assert.deepEqual(policy.parseSwaps(""), []);
});

test("compresses only when zram is preferred and has room", () => {
  assert.deepEqual(policy.checkZram(swaps(DISK, ZRAM)), { ok: true, reason: "", device: "zram0" });
  for (const lines of [
    [],
    [DISK],
    [ZRAM, "/dev/sda2 partition 100000000 0 100"],
    [ZRAM, "/dev/sda2 partition 100000000 0 200"],
    ["/dev/zram0 partition 4000000 3990000 100", DISK],
    ["/dev/zramdisk partition 4000000 0 100"],
  ]) {
    const result = policy.checkZram(swaps(...lines));
    assert.equal(result.ok, false, lines.join());
    assert.ok(result.reason);
  }
  assert.equal(policy.checkZram(swaps("/dev/zram0 partition 1000000 0 100"), 900 * MB).ok, false);
  // Full, but what is in there still takes RAM.
  const full = policy.checkZram(swaps("/dev/zram0 partition 4000000 3990000 100", DISK));
  assert.equal(full.device, "zram0");
  assert.equal(policy.checkZram(swaps(DISK)).device, undefined);
});

test("a second zram behind a disk does not count as room", () => {
  const full = "/dev/zram0 partition 1000000 999000 100";
  const disk = "/dev/sda2 partition 9000000 0 50";
  assert.equal(policy.checkZram(swaps(full, disk, "/dev/zram1 partition 9000000 0 10")).ok, false);
  assert.equal(policy.checkZram(swaps(full, disk, "/dev/zram1 partition 9000000 0 60")).ok, true);
});

test("parses counters in both formats", () => {
  assert.deepEqual(policy.parseCounters("anon 4096\nfile 12\n"), { anon: 4096, file: 12 });
  const status = "Name:\tWeb Content\nRssAnon:\t     100 kB\nVmSwap:\t       3 kB\nThreads:\t30\n";
  assert.deepEqual(policy.parseCounters(status), { RssAnon: 102400, VmSwap: 3072, Threads: 30 });
});

test("parses mm_stat", () => {
  assert.deepEqual(
    policy.parseMmStat("196132864 58470873 61001728        0 271360000       13        0      171    51371\n"),
    { origBytes: 196132864, usedBytes: 61001728 }
  );
  assert.equal(policy.parseMmStat(""), null);
});

test("budget", () => {
  assert.equal(policy.budgetBytes(1500, 16384 * MB), 1500 * MB);
  assert.equal(policy.budgetBytes(0, 16384 * MB), 4096 * MB);
  assert.equal(policy.budgetBytes(0, 1024 * MB), 512 * MB);
});

test("system sleep is not idle time", () => {
  assert.equal(policy.awakeIdleMs(NOW - 100, NOW, []), 100);
  assert.equal(policy.awakeIdleMs(NOW - 100, NOW, [{ from: NOW - 60, to: NOW - 10 }]), 50);
  assert.equal(policy.awakeIdleMs(NOW - 100, NOW, [{ from: NOW - 500, to: NOW - 40 }]), 40);
  assert.equal(policy.awakeIdleMs(NOW - 100, NOW, [{ from: NOW - 500, to: NOW - 400 }]), 100);
  assert.equal(policy.awakeIdleMs(NOW + 5, NOW, []), 0);
});

test("a sleep shows as a jump between the clocks", () => {
  assert.equal(policy.sleepSince(NOW - 500, NOW + 45, 545), null);
  assert.equal(policy.sleepSince(NOW - 500, NOW + 200, 500), null, "small steps are not a sleep");
  assert.equal(policy.sleepSince(NOW - 500, NOW - 5 * MIN, 500), null, "clock set back");
  const now = NOW + 60 * MIN + 45;
  const sleep = policy.sleepSince(NOW - 500, now, 545);
  assert.deepEqual(sleep, { from: now - 60 * MIN, to: now });
  assert.equal(policy.awakeIdleMs(NOW - MIN, now, [sleep]), MIN + 45);
});

test("process types", () => {
  for (const type of ["web", "webIsolated=https://a.b", "webCOOP+COEP=https://a.b", "file", "privilegedmozilla"]) {
    assert.equal(policy.remoteTypeBlock(type), "", type);
  }
  for (const type of ["extension", "privilegedabout", "prealloc", "inference", "webServiceWorker=https://a.b", "", null, undefined]) {
    assert.ok(policy.remoteTypeBlock(type), String(type));
  }
});

test("a process is compressed only if all its tabs are idle", () => {
  const block = (tabs, props, idleMs = 5 * MIN) => policy.compressBlock(proc(props), tabs, idleMs);
  assert.equal(block([tab()]), "");
  assert.equal(block([tab(), tab({ id: 2 })]), "");
  assert.ok(block([]));
  assert.ok(block([tab()], { contained: false }));
  assert.ok(block([tab()], { remoteType: "extension" }));
  assert.ok(block([tab({ idleMs: 4 * MIN })]));
  assert.equal(block([tab({ idleMs: 0 })], {}, 0), "");
  assert.equal(block([tab({ busy: "Playing media" })]), "Playing media");
  for (const other of [{ selected: true }, { busy: "Loading" }, { idleMs: MIN }]) {
    assert.ok(block([tab(), tab({ id: 2, ...other })]), JSON.stringify(other));
  }
  // Pinned and private tabs lose nothing by it.
  assert.equal(block([tab({ pinned: true, isPrivate: true })]), "");
});

test("does not compress again without a reason", () => {
  const tabs = [tab()];
  const record = { at: NOW - 5 * MIN, residual: 10 * MB, freed: 200 * MB, streak: 1 };
  const fresh = proc();
  const compressed = proc({ record });
  assert.equal(policy.isDue(fresh, tabs, NOW), true);
  assert.equal(policy.isWorthIt(fresh, tabs, 100 * MB), true);
  assert.equal(policy.isWorthIt(fresh, tabs, 10 * MB), false);

  assert.equal(policy.isDue(compressed, tabs, NOW), false);
  assert.equal(policy.isDue(compressed, tabs, NOW + 5 * MIN), true);
  assert.equal(policy.isWorthIt(compressed, tabs, 59 * MB), false);
  assert.equal(policy.isWorthIt(compressed, tabs, 60 * MB), true);

  // Used since: starts over.
  const used = [tab({ lastUsed: NOW - MIN })];
  assert.equal(policy.isDue(compressed, used, NOW), true);
  assert.equal(policy.isWorthIt(compressed, used, 30 * MB), true);
});

test("a compression that was cut short is tried again", () => {
  const tabs = [tab({ lastUsed: NOW - 60 * MIN })];
  const record = policy.nextRecord(null, tabs, NOW, 200 * MB, 198 * MB, false);
  assert.equal(record.residual, null);
  const process = proc({ record });
  assert.equal(policy.isDue(process, tabs, NOW + 9 * MIN), false);
  assert.equal(policy.isDue(process, tabs, NOW + 10 * MIN), true);
  assert.equal(policy.isWorthIt(process, tabs, 198 * MB), true);
  assert.equal(policy.isWorthIt(process, tabs, 10 * MB), false);
});

test("the user can compress again at any time", () => {
  const record = { at: NOW, residual: 30 * MB, freed: 200 * MB, streak: 1 };
  const compressed = proc({ record });
  assert.equal(policy.isWorthIt(compressed, [tab()], 40 * MB), false);
  assert.equal(policy.isWorthIt(compressed, [tab()], 40 * MB, true), true);
  assert.equal(policy.isWorthIt(compressed, [tab()], 10 * MB, true), false);
});

test("backs off when a process keeps growing back", () => {
  assert.equal(policy.retryDelayMs(1), 10 * MIN);
  assert.equal(policy.retryDelayMs(2), 20 * MIN);
  assert.equal(policy.retryDelayMs(3), 40 * MIN);
  assert.equal(policy.retryDelayMs(50), 240 * MIN);

  const tabs = [tab({ lastUsed: NOW - 60 * MIN })];
  let record = policy.nextRecord(null, tabs, NOW, 200 * MB, 10 * MB);
  assert.deepEqual(record, { at: NOW, residual: 10 * MB, freed: 190 * MB, streak: 1 });
  record = policy.nextRecord(record, tabs, NOW + 20 * MIN, 100 * MB, 10 * MB);
  assert.equal(record.streak, 2);
  record = policy.nextRecord(record, [tab({ lastUsed: NOW + 30 * MIN })], NOW + 40 * MIN, 1, 5);
  assert.equal(record.streak, 1);
  assert.equal(record.freed, 0);
});

test("reclaims in chunks and always stops", () => {
  assert.equal(policy.nextChunk(200 * MB, "ok", 0), 32 * MB);
  assert.equal(policy.nextChunk(20 * MB, "ok", 32 * MB), 20 * MB);
  assert.equal(policy.nextChunk(8 * MB, "ok", 32 * MB), 0);
  assert.equal(policy.nextChunk(200 * MB, "partial", 20 * MB), 32 * MB);
  assert.equal(policy.nextChunk(200 * MB, "partial", MB), 0);
  assert.equal(policy.nextChunk(200 * MB, "partial", -5 * MB), 0);
  assert.equal(policy.nextChunk(200 * MB, "error", 32 * MB), 0);
});

test("never unloads protected tabs", () => {
  const type = proc().remoteType;
  assert.equal(policy.unloadBlock(tab(), type), "");
  for (const props of [
    { selected: true },
    { busy: "Playing media" },
    { pinned: true },
    { isPrivate: true },
    { undiscardable: true },
    { unloaded: true },
  ]) {
    assert.ok(policy.unloadBlock(tab(props), type), JSON.stringify(props));
  }
  assert.ok(policy.unloadBlock(tab(), "extension"));
  assert.ok(policy.unloadBlock(tab(), null));
});

test("unloads by age, then oldest first until within the budget", () => {
  const options = {
    now: NOW,
    unloadIdleMs: 60 * MIN,
    budgetIdleMs: 5 * MIN,
    totalBytes: 1000 * MB,
    budgetBytes: 2000 * MB,
  };
  const tabs = [
    tab({ id: 1, idleMs: 6 * MIN }),
    tab({ id: 2, idleMs: 90 * MIN }),
    tab({ id: 3, idleMs: 30 * MIN }),
    tab({ id: 4, idleMs: 2 * MIN }),
  ];
  assert.deepEqual(policy.planUnload(tabs, options), [2]);
  assert.deepEqual(policy.planUnload(tabs, { ...options, budgetBytes: 950 * MB }), [2]);
  assert.deepEqual(policy.planUnload(tabs, { ...options, budgetBytes: 850 * MB }), [2, 3]);
  assert.deepEqual(policy.planUnload(tabs, { ...options, budgetBytes: 100 * MB }), [2, 3, 1]);
  assert.deepEqual(
    policy.planUnload([tab({ id: 9, idleMs: 90 * MIN, retryUnloadAt: NOW + 1 })], options),
    []
  );
  const many = Array.from({ length: 20 }, (_, id) => tab({ id, idleMs: 90 * MIN }));
  assert.equal(policy.planUnload(many, options).length, 5);
});

test("counts what compressed tabs still take when unloading", () => {
  const tabs = Array.from({ length: 8 }, (_, id) =>
    tab({ id, idleMs: (30 - id) * MIN, memoryBytes: 8 * MB, freeableBytes: 48 * MB })
  );
  const plan = policy.planUnload(tabs, {
    now: NOW,
    unloadIdleMs: 60 * MIN,
    budgetIdleMs: 5 * MIN,
    totalBytes: 1100 * MB,
    budgetBytes: 1000 * MB,
  });
  assert.deepEqual(plan, [0, 1, 2]);
});

test("describes tabs", () => {
  const usage = { resident: 5 * MB, swapped: 100 * MB };
  const awake = { resident: 100 * MB, swapped: 5 * MB };
  const record = { at: NOW - MIN, residual: 5 * MB, freed: 95 * MB, streak: 1 };
  const describe = (t, p = proc(), u = awake) => policy.describeTab(t, p, [t], u);
  assert.equal(describe(tab({ unloaded: true })).state, "unloaded");
  assert.equal(describe(tab({ selected: true })).state, "active");
  assert.deepEqual(describe(tab({ busy: "Loading" })), { state: "protected", reason: "Loading" });
  assert.equal(describe(tab(), proc({ remoteType: "extension" })).state, "protected");
  assert.deepEqual(describe(tab()), { state: "idle", reason: "" });
  assert.equal(describe(tab(), proc({ record }), usage).state, "compressed");
  assert.equal(describe(tab(), proc({ record }), awake).state, "idle");
  assert.equal(describe(tab({ lastUsed: NOW }), proc({ record }), usage).state, "idle");
  assert.deepEqual(describe(tab({ pinned: true })), { state: "idle", reason: "Pinned tabs stay loaded" });
  assert.deepEqual(describe(tab(), proc({ contained: false })), { state: "idle", reason: "" });
  assert.equal(describe(tab(), proc({ skipped: "Shares" })).reason, "Shares");
  const shared = policy.describeTab(tab(), proc(), [tab(), tab({ id: 2, selected: true })], awake);
  assert.deepEqual(shared, { state: "idle", reason: "Shares a process with a tab in use" });
});
