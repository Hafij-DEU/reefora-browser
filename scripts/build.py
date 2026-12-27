#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Makes Reefora Browser out of an unpacked Helium release.

usage: build.py HELIUM_DIR OUT_DIR HELPERS_DIR

OUT_DIR gets the program folder, as it is in /usr/lib/astra-browser. Changed
are the name, the pictures, the panel of the built-in ad blocker and the
settings of a new profile. Added are the Reefora extension and the two helpers.
"""
import hashlib, io, json, os, re, shutil, struct, subprocess, sys, tempfile, zipfile
from pathlib import Path

sys.dont_write_bytecode = True
from PIL import Image
from pak import Pak

project = Path(__file__).resolve().parent.parent
helium, out, helpers = (Path(a).resolve() for a in sys.argv[1:4])
LIB = os.environ.get("ASTRA_LIB", "/usr/lib/astra-browser")  # Another one for tests.
SHIELDS_ID = "blockjmkbacgjkknlgpkjjiijinjdanf"
KEY = project / "packaging/extension-key.pem"
START_KEY = project / "packaging/start-key.pem"


def openssl(*args, data=None):
    return subprocess.run(["openssl", *args], input=data, stdout=subprocess.PIPE, check=True).stdout


def varint(n):
    o = b""
    while n > 127:
        o, n = o + bytes([n & 127 | 128]), n >> 7
    return o + bytes([n])


def field(n, data):
    return varint(n << 3 | 2) + varint(len(data)) + data


def public_key(key):
    """Of the key that decides the ID of an extension."""
    if not key.exists():
        key.write_bytes(openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"))
    return openssl("pkey", "-in", str(key), "-pubout", "-outform", "DER")


def extension_id(key):
    return "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(public_key(key)).digest()[:16].hex())


def make_crx(folder, target, key, replace=None):
    """Packs an extension (CRX3)."""
    public = public_key(key)
    digest = hashlib.sha256(public).digest()[:16]
    def read(p):
        data = p.read_bytes()
        for old, new in (replace or {}).items():
            data = data.replace(old.encode(), new.encode()) if p.suffix == ".js" else data
        return data

    with tempfile.NamedTemporaryFile() as f:
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.rglob("*")):
                if p.is_file():
                    z.writestr(zipfile.ZipInfo(str(p.relative_to(folder)), (2026, 1, 1, 0, 0, 0)), read(p), zipfile.ZIP_DEFLATED)
        f.flush()
        archive = Path(f.name).read_bytes()
    signed = field(1, digest)
    text = b"CRX3 SignedData\0" + struct.pack("<I", len(signed)) + signed + archive
    signature = openssl("dgst", "-sha256", "-sign", str(key), data=text)
    header = field(2, field(1, public) + field(2, signature)) + field(10000, signed)
    target.write_bytes(b"Cr24" + struct.pack("<II", 3, len(header)) + header + archive)


def once(text, old, new):
    if text.count(old) != 1:
        raise SystemExit(f"Helium changed: {text.count(old)} times {old[:60]!r}")
    return text.replace(old, new)


def find(pak, *needles):
    hits = [k for k in pak.order if all(n in pak.get(k) for n in needles)]
    if len(hits) != 1:
        raise SystemExit(f"Helium changed: {len(hits)} resources with {needles}")
    return hits[0]


def picture(data):
    if data[:4] == b"\x89PNG" or data[8:12] == b"WEBP":
        return Image.open(io.BytesIO(data)).convert("RGBA")


def replace_logos(root):
    """Puts Reefora's icon where Helium's is."""
    small = lambda i: [c for p in i.resize((8, 8)).get_flattened_data() for c in p]
    logo = small(Image.open(root / "product_logo_256.png").convert("RGBA"))
    count = 0
    for name in ("chrome_100_percent.pak", "chrome_200_percent.pak", "resources.pak"):
        pak = Pak(root / name)
        for k in pak.order:
            i = picture(pak.data[k])
            if i and i.size[0] == i.size[1] >= 12 and sum(abs(a - b) for a, b in zip(small(i), logo)) / 256 < 15:
                f = io.BytesIO()
                size = i.size[0]
                source = project / f"branding/{size}.png"
                if not source.exists():
                    source = project / f"branding/{512 if size > 48 else 48 if size > 24 else 24}.png"
                mine = Image.open(source).convert("RGBA").resize(i.size, Image.LANCZOS)
                mine.save(f, "WEBP" if pak.data[k][8:12] == b"WEBP" else "PNG", lossless=True)
                pak.data[k] = f.getvalue()
                count += 1
        pak.save(root / name)
    if count < 9:
        raise SystemExit(f"Helium changed: only {count} logos found")
    shutil.copy2(project / "branding/256.png", root / "product_logo_256.png")
    print(f"{count} logos replaced")


def replace_shields(pak, manifest):
    """The toolbar icon of the ad blocker: blocking, loading, off."""
    count = 0
    for k in range(manifest, manifest + 150):
        i = picture(pak.data.get(k, b""))
        if not i or i.size[0] != i.size[1] or i.size[0] not in (16, 32, 64, 128):
            continue
        r, g, b, a = i.getpixel((i.size[0] // 2, i.size[1] * 3 // 4))
        state = "loading" if r > 200 and b < 60 else "on" if r > 90 and g < 40 else "off" if abs(r - g) < 25 else None
        if state and a > 40:
            pak.data[k] = (project / f"shields/icon-{state}-{i.size[0]}.png").read_bytes()
            count += 1
    print(f"{count} shield icons replaced")


def allow_passwords(program):
    """Lets the browser save passwords.

    Helium's disable-password-manager.patch adds a policy handler that turns
    credentials_enable_service and credentials_enable_passkeys off, whatever the
    user wants. Its ApplyPolicySettings() returns at once here, which is the same
    as leaving that patch out, so both are settings of the user again.
    """
    data = bytearray(program.read_bytes())
    # Up to "lea rsi, [name of the first setting]"
    start = bytes.fromhex("554889e5415741564154534883ec204889d34531ff4c8d75c045883e41b40145886618488d35")
    hits = [m.start() for m in re.finditer(re.escape(start), bytes(data))]
    phoff, count = struct.unpack_from("<Q", data, 32)[0], struct.unpack_from("<H", data, 56)[0]
    parts = [struct.unpack_from("<IIQQQQ", data, phoff + 56 * i) for i in range(count)]
    parts = [(off, va, size) for kind, _, off, va, _, size in parts if kind == 1]
    address = lambda o: next(va + o - off for off, va, size in parts if off <= o < off + size)
    offset = lambda a: next((off + a - va for off, va, size in parts if va <= a < va + size), 0)
    right = []
    for h in hits:
        end = h + len(start) + 4
        name = offset(address(end) + struct.unpack_from("<i", data, end - 4)[0])
        if data[name:name + 27] == b"credentials_enable_service\0":
            right.append(h)
    if len(right) != 1:
        raise SystemExit(f"Helium changed: {len(right)} places that turn passwords off")
    data[right[0]] = 0xC3  # ret
    program.write_bytes(data)
    print("passwords allowed")


def thicker_outline(program):
    """The outline of a tab in a container is 1 pixel wide, a stroke of twice the
    scale of which the outer half is cut off (ContainerTabAccent::Paint). This
    makes it 2.5 pixels: adding to the exponent of the number multiplies it."""
    before = bytes.fromhex("f30f1045dc" "f30f58c0" "f30f114310" "0f2845e0" "0fc645c024")
    after = bytes.fromhex("8b45dc" "0500002001" "894310" "909090" "0f2845e0" "0fc645c024")
    data = program.read_bytes()
    if data.count(before) != 1 or len(before) != len(after):
        raise SystemExit("Helium changed: the outline of container tabs")
    mode = program.stat().st_mode
    program.unlink()  # Not the file that this one may be a link to.
    program.write_bytes(data.replace(before, after))
    program.chmod(mode)


def space_before_tabs(program, width=32):
    """Space to grab or right-click the window, at the left of the tabs.

    BrowserFrameViewLinux::GetBrowserLayoutParams returns the area of the window
    and what is taken at both ends of the tabs: width and height at 0x10 (left)
    and 0x20 (right, the window buttons). Its end now jumps to a gap between two
    functions, where the left gets a width, and the height of the right."""
    data = bytearray(program.read_bytes())
    end = bytes.fromhex("4c89f7" "488b5db8" "4889de" "e8")  # Last call; its address follows.
    rest = bytes.fromhex("4889d8" "4883c458" "5b" "415c" "415d" "415e" "415f" "5d" "c3" "4881c6b8010000" "488d7da0")
    found = [m.end() + 4 for m in re.finditer(re.escape(end), data) if data[m.end() + 4:].startswith(rest)]
    if len(found) != 1:
        raise SystemExit("Helium changed: the space before the tabs")
    at = found[0]
    code = bytes.fromhex("8b4324" "894314" "c74310") + struct.pack("<f", width) + rest[:7]
    # Nothing runs in the filling between functions. One byte stays before it.
    gap = min((m.start() + 1 for m in re.finditer(rb"\xcc{%d,}" % (len(code) + 7), data)), key=lambda g: abs(g - at), default=None)
    if gap is None or abs(gap - at) > 1 << 30 or not in_code(data, at, gap):
        raise SystemExit("No gap for the space before the tabs")
    data[gap:gap + len(code) + 5] = code + b"\xe9" + struct.pack("<i", at + 7 - (gap + len(code) + 5))
    data[at:at + 7] = b"\xe9" + struct.pack("<i", gap - (at + 5)) + b"\x66\x90"
    mode = program.stat().st_mode
    program.unlink()
    program.write_bytes(data)
    program.chmod(mode)


def in_code(data, *places):
    """All of them in the part of the program that is executed."""
    table, count = struct.unpack_from("<Q", data, 32)[0], struct.unpack_from("<H", data, 56)[0]
    for i in range(count):
        kind, flags, start, _, _, size = struct.unpack_from("<IIQQQQ", data, table + 56 * i)
        if kind == 1 and flags & 1:
            return all(start <= p < start + size - 64 for p in places)
    return False


# The title is what an extension can see of this page. It is set again and again,
# because the page sets its own while it loads.
CONTAINERS_JS = """{
const read = url => { try { return JSON.parse(decodeURIComponent(url.split("#reefora=")[1])); } catch { return null; } };
let timer = 0;
const answer = async request => {
  clearInterval(timer);
  if (!request) return;
  const name = t => t?.containerId ? t.containerId : t?.temporaryContainer ? "temporary" : "none";
  const out = {};
  try {
    const h = ContainersSettingsHandler.getRemote();
    out.before = name((await h.getNewTabTarget()).target);
    out.list = (await h.getContainers()).containers.map(c => ({ id: c.id, name: c.name.slice(0, 40), color: c.backgroundColor.value }));
    const wanted = request.target;
    if (wanted !== undefined) {
      const { error } = await h.setNewTabTarget(wanted === "none" ? null : wanted === "temporary" ? { temporaryContainer: true } : { containerId: wanted });
      if (error) out.error = "This container is not there any more.";
    }
    out.target = name((await h.getNewTabTarget()).target);
  } catch (e) {
    out.error = String(e?.message ?? e);
  }
  const show = () => { document.title = ""; document.title = `reefora:${request.n}:${JSON.stringify(out)}`; };
  show();
  timer = setInterval(show, 150);
};
answer(read(performance.getEntriesByType("navigation")[0]?.name ?? location.href));
addEventListener("hashchange", () => answer(read(location.href)));
}
"""


def main():
    if out.exists():
        raise SystemExit(f"{out} exists")
    shutil.copytree(helium, out, symlinks=True)
    for name in ("chromedriver", "helium-wrapper", "helium.desktop", "apparmor.cfg", "chrome"):
        p = out / name
        if p.is_symlink() or p.exists():
            p.unlink()
    (out / "helium").rename(out / "astra-browser")
    thicker_outline(out / "astra-browser")
    space_before_tabs(out / "astra-browser")

    allow_passwords(out / "astra-browser")

    version = json.loads((project / "extension/changelog.json").read_text())["releases"][0]["version"]
    manifest = json.loads((project / "extension/manifest.json").read_text())
    if manifest["version"] != version:
        raise SystemExit("manifest.json and changelog.json have different versions")
    (out / "extensions").chmod(0o755)
    astra_id = extension_id(KEY)
    ids = {"@ASTRA_ID@": astra_id, "@START_ID@": extension_id(START_KEY)}
    ours = {}
    for folder, name, key in (("extension", "astra", KEY), ("extension-start", "start", START_KEY)):
        make_crx(project / folder, out / f"extensions/{name}.crx", key, ids)
        ours[extension_id(key)] = {
            "external_crx": f"{LIB}/extensions/{name}.crx",
            "external_version": json.loads((project / folder / "manifest.json").read_text())["version"]}
    (out / "extensions/external_extensions.json").write_text(json.dumps(ours, indent=2))

    # The small WhatsApp for calls loads this one from its folder.
    shutil.copytree(project / "ring", out / "ring")
    shutil.copy(project / "extension/card.js", out / "ring/card.js")

    replace_logos(out)

    # The ad blocker's panel
    pak = Pak(out / "resources.pak")
    shields = {n: (project / f"shields/panel.{n}").read_text() for n in ("html", "css", "js")}
    k = find(pak, b'<html id="uBO-popup-panel">')
    text = pak.get(k).decode()
    pak.put(k, once(text, '<div id="panes">', shields["html"] + '<div id="panes">').encode())
    k = find(pak, b"what: 'getPopupData'", b"popupPanelSections")
    pak.put(k, pak.get(k) + shields["js"].replace("@ASTRA_ID@", astra_id).encode())
    k = find(pak, b"#moreOrLess", b"#firewall-vspacer")
    pak.put(k, pak.get(k) + shields["css"].encode())
    k = find(pak, b"case 'saveLocalSettings':", b"import './")
    pak.put(k, pak.get(k) + (project / "shields/background.js").read_bytes().replace(b"@ASTRA_ID@", astra_id.encode()))
    k = find(pak, b'"short_name": "uBlock')
    m = json.loads(pak.get(k))
    m["browser_action"]["default_title"] = "Shields"
    m["permissions"] += ["passwordsPrivate", "bookmarks"]
    replace_shields(pak, k)
    pak.put(k, json.dumps(m, ensure_ascii=False, indent=2).encode())
    # The settings page answers extension/containers.js: it is the only one that
    # may say in which container new tabs open. Websites cannot open it.
    if astra_id != "iplihfgjokgfigjalagdboabmgjhbbfj":
        raise SystemExit("packaging/astra-browser has another extension ID")
    k = find(pak, b'const ENABLED_PREF="helium.containers.enabled"')
    text = pak.get(k).decode()
    pak.put(k, once(text, 'const ENABLED_PREF="helium.containers.enabled"', CONTAINERS_JS + 'const ENABLED_PREF="helium.containers.enabled"').encode())
    pak.save(out / "resources.pak")

    # The name. Texts about Helium's own servers and authors keep it.
    keep = re.compile(rb"The Helium Authors|Helium open source project|Helium Root Store|Helium('s)? (push )?(services|servers?)\b|imput")
    english = Pak(out / "locales/en-US.pak")
    theirs = {k for k in english.order if keep.search(english.get(k))}
    changed = 0
    # This is on the setup page, and was true for Helium.
    k = find(english, b"doesn't have a built-in password manager")
    english.put(k, b"Reefora saves passwords on this computer, without sync. If you want something else, you can install a password manager from the Web Store.")
    k = find(english, b"Default container for new tabs")
    english.put(k, b"Container for new tabs, until Reefora closes")
    english.save(out / "locales/en-US.pak")
    for path in sorted((out / "locales").glob("*.pak")):
        pak = Pak(path)
        for k in pak.order:
            t = pak.get(k)
            if b"Helium" in t and k not in theirs:
                pak.data[k] = t.replace(b"Helium", b"Reefora")
                changed += 1
        pak.save(path)
    print(f"{changed} texts renamed, {len(theirs)} kept")

    (out / "initial_preferences").write_text(json.dumps({
        "distribution": {"make_chrome_default": False, "make_chrome_default_for_user": False,
                         "suppress_first_run_default_browser_prompt": True},
        "session": {"restore_on_startup": 1},
        "extensions": {"pinned_extensions": [SHIELDS_ID], "pinned_by_default": False},
        "credentials_enable_service": True,
        "intl": {"selected_languages": "en-US,en", "accept_languages": "en-US,en"},
        "profile": {"password_manager_leak_detection": False},
        "bookmark_bar": {"show_on_all_tabs": True},
        "helium": {"containers": {"enabled": True}},
    }, indent=2))
    shutil.copy2(project / "packaging/astra-profiles", out / "astra-profiles")
    (out / "astra-profiles").chmod(0o755)
    for name in ("astra-memory", "astra-notify"):
        shutil.copy2(helpers / name, out / name)
    (out / "native-messaging.json").write_text(json.dumps({
        "name": "io.github.astrabrowser.notify", "description": "Website apps and notifications for Reefora Browser",
        "path": f"{LIB}/astra-notify", "type": "stdio", "allowed_origins": [f"chrome-extension://{astra_id}/"]}, indent=2))
    print("extension", astra_id)


main()
