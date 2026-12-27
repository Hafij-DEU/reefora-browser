// SPDX-License-Identifier: GPL-3.0-only
//! Website notifications and website apps for Reefora Browser.
//!
//! usage: astra-notify daemon
//!        astra-notify chrome-extension://ID/     (started by the browser)
//!
//! The daemon keeps one connection to the push service open, so websites the
//! user picked can notify while the browser is closed. It only runs while there
//! is such a website. Started by the browser, the program answers one request
//! of the built-in Reefora extension, and passes some of them to the daemon.
//!
//! WhatsApp does not send its calls to closed browsers, so the daemon can also
//! keep a WhatsApp without a window (ring.rs).

mod apps;
mod crypto;
mod daemon;
mod notify;
mod push;
mod ring;

use serde_json::{json, Value};
use std::os::fd::AsRawFd;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::os::unix::net::UnixStream;
use std::path::PathBuf;
use std::process::{Command, ExitCode, Stdio};
use std::time::Duration;
use std::{env, fs, thread};

const MAX_REQUEST: usize = 8 << 20;

fn home() -> PathBuf {
    env::var_os("HOME").map(PathBuf::from).unwrap_or_else(|| "/".into())
}

fn xdg(name: &str, fallback: &str) -> PathBuf {
    env::var_os(name)
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .unwrap_or_else(|| home().join(fallback))
}

pub fn config_home() -> PathBuf {
    xdg("XDG_CONFIG_HOME", ".config")
}

pub fn data_home() -> PathBuf {
    xdg("XDG_DATA_HOME", ".local/share")
}

pub fn socket_path() -> Option<PathBuf> {
    let dir = env::var_os("XDG_RUNTIME_DIR").map(PathBuf::from)?;
    dir.is_absolute().then(|| dir.join("astra-notify.sock"))
}

/// The command that starts the browser.
pub fn browser() -> String {
    env::var("ASTRA_BROWSER_COMMAND").unwrap_or_else(|_| "/usr/bin/astra-browser".into())
}

/// "https://host" of an https address, or None.
pub fn origin(url: &str) -> Option<String> {
    let rest = url.strip_prefix("https://")?;
    let host = rest.split(['/', '?', '#']).next()?;
    let ok = !host.is_empty()
        && host.bytes().all(|b| b.is_ascii_alphanumeric() || b"-.:".contains(&b));
    ok.then(|| format!("https://{}", host.to_ascii_lowercase()))
}

/// After an update the daemon of the version before still runs. Ends it.
fn current(stream: UnixStream) -> io::Result<UnixStream> {
    let mut peer = libc::ucred { pid: 0, uid: 0, gid: 0 };
    let mut size = size_of::<libc::ucred>() as libc::socklen_t;
    // SAFETY: the pointers are valid, and size is that of peer.
    let got = unsafe {
        libc::getsockopt(stream.as_raw_fd(), libc::SOL_SOCKET, libc::SO_PEERCRED, (&raw mut peer).cast(), &mut size)
    };
    let old = |pid: i32| fs::read_link(format!("/proc/{pid}/exe")).is_ok_and(|p| p.to_string_lossy().ends_with(" (deleted)"));
    if got != 0 || peer.pid <= 1 || !old(peer.pid) {
        return Ok(stream);
    }
    // SAFETY: a signal to a process of the same user.
    unsafe { libc::kill(peer.pid, libc::SIGTERM) };
    for _ in 0..40 {
        if fs::metadata(format!("/proc/{}", peer.pid)).is_err() {
            break;
        }
        thread::sleep(Duration::from_millis(50));
    }
    Err(io::ErrorKind::ConnectionRefused.into())
}

fn ask_daemon(request: &Value) -> io::Result<Value> {
    let path = socket_path().ok_or(io::ErrorKind::NotFound)?;
    let mut stream = match UnixStream::connect(&path).and_then(current) {
        Ok(s) => s,
        // Nothing to do for a daemon that has no websites.
        Err(_) if request["cmd"] != "subscribe" && request["on"] != true && !daemon::needed() => {
            return Ok(json!({"ok": true, "sites": []}));
        }
        Err(_) => {
            Command::new(env::current_exe()?)
                .arg("daemon")
                .current_dir("/")
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()?;
            let mut tries = 0;
            loop {
                thread::sleep(Duration::from_millis(50));
                match UnixStream::connect(&path) {
                    Ok(s) => break s,
                    Err(e) if tries > 60 => return Err(e),
                    Err(_) => tries += 1,
                }
            }
        }
    };
    stream.set_read_timeout(Some(Duration::from_secs(25)))?;
    writeln!(stream, "{request}")?;
    let mut line = String::new();
    BufReader::new(stream).read_line(&mut line)?;
    serde_json::from_str(&line).map_err(io::Error::from)
}

fn answer(request: &Value, from: &str) -> Value {
    // The part inside WhatsApp may only do what it is there for.
    let ring = request["cmd"].as_str().unwrap_or("").starts_with("ring-");
    if ring != from.contains(ring::EXTENSION) {
        return json!({"ok": false, "error": "not allowed"});
    }
    let result = match request["cmd"].as_str().unwrap_or("") {
        "info" => Ok(json!({
            "ok": true,
            "version": env!("CARGO_PKG_VERSION"),
            // Astra 1 kept its data here.
            "upgraded": home().join(".astra").is_dir(),
            "apps": apps::list(),
            // Set by the start script; the browser passes its environment on.
            "extensions": env::var("ASTRA_EXTENSIONS_STAMP").unwrap_or_default(),
        })),
        "low-memory" => low_memory(request["on"].as_bool()),
        "containers" => save_containers(request),
        "container-list" => save_container_list(request),
        "app-add" => apps::add(request),
        "app-remove" => apps::remove(request),
        "subscribe" | "unsubscribe" | "open" | "sites" | "ring" | "ring-state" | "ring-show" | "ring-close" => {
            ask_daemon(request)
        }
        _ => Err(io::Error::new(io::ErrorKind::InvalidInput, "unknown command")),
    };
    result.unwrap_or_else(|e| json!({"ok": false, "error": e.to_string()}))
}

/// The containers for the next start and for links from other programs. The
/// start script looks for the file astra-links.
fn save_containers(request: &Value) -> io::Result<Value> {
    let file = env::var_os("ASTRA_LOW_MEMORY_FILE").map(PathBuf::from).filter(|p| p.is_absolute()).ok_or(io::ErrorKind::NotFound)?;
    let known = |key: &str| {
        request[key].as_str().filter(|v| !v.is_empty() && v.len() < 60 && v.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-'))
    };
    let (Some(start), Some(links)) = (known("start"), known("links")) else {
        return Err(io::ErrorKind::InvalidInput.into());
    };
    write_private(&file.with_file_name("astra-containers.json"), json!({"start": start}).to_string().as_bytes())?;
    let flag = file.with_file_name("astra-links");
    if links != "none" {
        write_private(&flag, b"")?;
    } else if flag.exists() {
        fs::remove_file(&flag)?;
    }
    Ok(json!({"ok": true}))
}

/// "Low memory mode": the start script looks for this file, so a change counts
/// from the next start. "active" is how the browser runs now.
fn low_memory(on: Option<bool>) -> io::Result<Value> {
    let file = env::var_os("ASTRA_LOW_MEMORY_FILE").map(PathBuf::from).filter(|p| p.is_absolute()).ok_or(io::ErrorKind::NotFound)?;
    match on {
        Some(true) => write_private(&file, b"")?,
        Some(false) if file.exists() => fs::remove_file(&file)?,
        _ => {}
    }
    let active = env::var("ASTRA_LOW_MEMORY").is_ok_and(|v| v == "1");
    Ok(json!({"ok": true, "on": file.exists(), "active": active}))
}

/// Chromium's native messaging: a 32 bit length, then JSON.
fn native_host(from: &str) -> io::Result<()> {
    let mut size = [0; 4];
    io::stdin().read_exact(&mut size)?;
    let size = u32::from_ne_bytes(size) as usize;
    if size > MAX_REQUEST {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let mut body = vec![0; size];
    io::stdin().read_exact(&mut body)?;
    // A daemon started from here must outlive the browser's wait for us.
    let reply = answer(&serde_json::from_slice(&body)?, from).to_string();
    let mut out = io::stdout().lock();
    out.write_all(&(reply.len() as u32).to_ne_bytes())?;
    out.write_all(reply.as_bytes())?;
    out.flush()
}

fn main() -> ExitCode {
    let result = match env::args().nth(1).as_deref() {
        Some("daemon") => daemon::run(),
        Some("setup") if env::args().len() == 3 => {
            setup(&PathBuf::from(env::args_os().nth(2).unwrap_or_default()))
        }
        Some("show-bookmarks") if env::args().len() == 3 => {
            show_bookmarks(&PathBuf::from(env::args_os().nth(2).unwrap_or_default()))
        }
        Some("start") if env::args().len() == 3 => {
            start(&PathBuf::from(env::args_os().nth(2).unwrap_or_default()))
        }
        Some("tidy") if env::args().len() == 3 => {
            let folder = PathBuf::from(env::args_os().nth(2).unwrap_or_default());
            if running(&folder) { Ok(()) } else { delete_private(&folder).map(drop) }
        }
        Some("sleep-tabs") if env::args().len() == 3 => {
            sleep_tabs(&PathBuf::from(env::args_os().nth(2).unwrap_or_default()))
        }
        Some(a) if a.starts_with("chrome-extension://") => native_host(a),
        _ => {
            eprintln!("usage: astra-notify daemon");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = result {
        eprintln!("astra-notify: {e}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

/// Settings of the browser that Reefora starts with. The start script calls this
/// once for each profile, while the browser is not running.
fn setup(profile: &std::path::Path) -> io::Result<()> {
    change(&profile.join("Local State"), |all| {
        // Larger tabs and address bar
        set_default(all, &["helium", "browser", "ui_density"], json!(1));
    })?;
    change(&profile.join("Default/Preferences"), |all| {
        // Offer to save passwords, on this computer
        set_default(all, &["credentials_enable_service"], json!(true));
        // Would ask a server about passwords
        set_default(all, &["profile", "password_manager_leak_detection"], json!(false));
        // No icon in the toolbar for every extension, and none for Reefora's updater
        set_default(all, &["extensions", "pinned_by_default"], json!(false));
        if let Some(Value::Array(pinned)) = all.pointer_mut("/extensions/pinned_extensions") {
            pinned.retain(|id| id != "kadckmbomfppjnjhfcpachpicnmogaim");
        }
        // Ask websites for English
        english(all);
    })
}

/// Shows the bookmarks bar, which profiles from before 2.5.0 have hidden. Once
/// for each profile, so it stays hidden when the user hides it again.
fn show_bookmarks(profile: &std::path::Path) -> io::Result<()> {
    change(&profile.join("Default/Preferences"), |all| {
        set_default(all, &["bookmark_bar", "show_on_all_tabs"], json!(true));
        if let Some(shown) = all.pointer_mut("/bookmark_bar/show_on_all_tabs") {
            *shown = json!(true);
        }
    })
}

/// Tabs that were not used for a while leave the memory, until they are clicked.
/// Only when the user has not chosen yet.
fn sleep_tabs(profile: &std::path::Path) -> io::Result<()> {
    change(&profile.join("Local State"), |all| {
        // 2 is "on"
        set_default(all, &["performance_tuning", "high_efficiency_mode", "state"], json!(2));
    })
}

/// Is this profile open in a browser?
fn running(dir: &std::path::Path) -> bool {
    let Ok(link) = fs::read_link(dir.join("SingletonLock")) else { return false };
    let link = link.to_string_lossy().into_owned();
    let Some(pid) = link.rsplit('-').next().and_then(|p| p.parse::<u32>().ok()) else { return false };
    fs::read(format!("/proc/{pid}/cmdline")).is_ok_and(|c| String::from_utf8_lossy(&c).contains("astra-browser"))
}

/// The containers, for the window that asks at the start which one to open.
fn save_container_list(request: &Value) -> io::Result<Value> {
    let file = env::var_os("ASTRA_LOW_MEMORY_FILE").map(PathBuf::from).filter(|p| p.is_absolute()).ok_or(io::ErrorKind::NotFound)?;
    if !request["ask"].is_boolean() || !request["list"].is_array() {
        return Err(io::ErrorKind::InvalidInput.into());
    }
    let list = json!({"ask": request["ask"], "list": request["list"]});
    write_private(&file.with_file_name("astra-container-list.json"), list.to_string().as_bytes())?;
    Ok(json!({"ok": true}))
}

/// The browser names the folder of a container after the start of a hash.
fn container_folder(id: &str) -> String {
    let hash = ::ring::digest::digest(&::ring::digest::SHA256, id.as_bytes());
    hash.as_ref()[..6].iter().map(|b| format!("{b:02X}")).collect()
}

fn container_ids(value: &Value, ids: &mut Vec<String>) {
    match value {
        Value::Object(map) => for (key, v) in map {
            ids.push(key.clone());
            container_ids(v, ids);
        },
        Value::Array(list) => list.iter().for_each(|v| container_ids(v, ids)),
        Value::String(text) => ids.push(text.clone()),
        _ => {}
    }
}

/// Deletes what private tabs have stored, while the browser is closed. Returns
/// their containers.
///
/// The browser forgets such a container when it closes, but leaves its folder.
/// So these are the folders that were not there at the start (see
/// `note_folders`) and that belong to no container the browser knows.
fn delete_private(folder: &std::path::Path) -> io::Result<Vec<String>> {
    let Ok(text) = fs::read(folder.join("Default/Preferences")) else { return Ok(Vec::new()) };
    let all: Value = serde_json::from_slice(&text)?;
    let Some(containers) = all.pointer("/helium/containers") else { return Ok(Vec::new()) };
    let mut ids = Vec::new();
    container_ids(containers, &mut ids);
    let private: Vec<String> = ids.iter().filter(|id| id.starts_with("t-")).cloned().collect();
    ids.retain(|id| !id.starts_with("t-"));
    let before: Option<Vec<String>> = fs::read(folder.join("astra-folders.json")).ok().and_then(|t| serde_json::from_slice(&t).ok());
    let mut keep: Vec<String> = ids.iter().map(|id| container_folder(id)).collect();
    let gone: Vec<String> = private.iter().map(|id| container_folder(id)).collect();
    let sure = before.is_some();
    keep.extend(before.unwrap_or_default());
    for dir in fs::read_dir(folder.join(CONTAINER_FOLDERS)).into_iter().flatten().flatten() {
        let name = dir.file_name().to_string_lossy().into_owned();
        let ours = name.len() == 12 && name.bytes().all(|b| b.is_ascii_hexdigit());
        if ours && (gone.contains(&name) || (sure && !keep.contains(&name))) {
            fs::remove_dir_all(dir.path())?;
        }
    }
    Ok(private)
}

const CONTAINER_FOLDERS: &str = "Default/Storage/ext/containers";

fn note_folders(folder: &std::path::Path) -> io::Result<()> {
    let names: Vec<String> = fs::read_dir(folder.join(CONTAINER_FOLDERS)).into_iter().flatten().flatten()
        .map(|d| d.file_name().to_string_lossy().into_owned()).collect();
    write_private(&folder.join("astra-folders.json"), json!(names).to_string().as_bytes())
}

/// Before each start: a profile that is new asks websites for English, and new
/// tabs open in the container that the user chose for the start.
fn start(folder: &std::path::Path) -> io::Result<()> {
    for entry in fs::read_dir(folder)?.flatten() {
        let (dir, name) = (entry.path(), entry.file_name());
        let ours = name == "Default" || name.to_string_lossy().starts_with("Profile ");
        let done = dir.join("astra-english");
        if !ours || !dir.join("Preferences").exists() || done.exists() {
            continue;
        }
        change(&dir.join("Preferences"), |all| {
            english(all);
            set_default(all, &["helium", "containers", "enabled"], json!(true));
        })?;
        write_private(&done, b"")?;
    }
    let private = delete_private(folder)?;
    if !private.is_empty() {
        change(&folder.join("Default/Preferences"), |all| {
            if let Some(used) = all.pointer_mut("/helium/containers/used").and_then(Value::as_object_mut) {
                used.retain(|id, _| !private.contains(id));
            }
        })?;
    }
    note_folders(folder)?;
    let Ok(wish) = fs::read(folder.join("astra-containers.json")) else { return Ok(()) };
    let wish: Value = serde_json::from_slice(&wish)?;
    let state: Value = fs::read(folder.join("Local State")).ok().and_then(|t| serde_json::from_slice(&t).ok()).unwrap_or_default();
    let last = state["profile"]["last_used"].as_str().filter(|n| !n.contains('/') && !n.starts_with('.')).unwrap_or("Default");
    let path = folder.join(last).join("Preferences");
    let target = target(wish["start"].as_str().unwrap_or("none"));
    let now: Value = serde_json::from_slice(&fs::read(&path)?)?;
    if now.pointer("/helium/containers/new_tab_target") == target.as_ref() {
        return Ok(());
    }
    change(&path, |all| set_target(all, target))
}

/// The browser's own way to write down where new tabs open.
fn target(name: &str) -> Option<Value> {
    match name {
        "none" => None,
        "temporary" => Some(json!({"temporary_container": true})),
        id => Some(json!({"container_id": id})),
    }
}

fn set_target(all: &mut Value, target: Option<Value>) {
    set_default(all, &["helium", "containers", "enabled"], json!(true));
    if let Some(map) = all.pointer_mut("/helium/containers").and_then(Value::as_object_mut) {
        match target {
            Some(t) => map.insert("new_tab_target".into(), t),
            None => map.remove("new_tab_target"),
        };
    }
}

fn english(all: &mut Value) {
    for key in ["selected_languages", "accept_languages"] {
        set_default(all, &["intl", key], json!(""));
        if let Some(languages) = all.pointer_mut(&format!("/intl/{key}")) {
            *languages = json!("en-US,en");
        }
    }
}

/// Changes a JSON file, which need not be there yet.
fn change(path: &std::path::Path, edit: impl FnOnce(&mut Value)) -> io::Result<()> {
    let mut all = match fs::read(path) {
        Ok(text) => serde_json::from_slice(&text)?,
        Err(e) if e.kind() == io::ErrorKind::NotFound => json!({}),
        Err(e) => return Err(e),
    };
    if !all.is_object() {
        return Err(io::ErrorKind::InvalidData.into());
    }
    edit(&mut all);
    write_private(path, all.to_string().as_bytes())
}

/// Sets a value that is not there yet, and says if it did.
fn set_default(all: &mut Value, keys: &[&str], value: Value) -> bool {
    let mut at = all;
    for key in keys {
        let Some(map) = at.as_object_mut() else { return false };
        at = map.entry(*key).or_insert_with(|| json!({}));
    }
    let new = at.as_object().is_some_and(|m| m.is_empty());
    if new {
        *at = value;
    }
    new
}

/// Writes a file so that it is always complete, readable only by the user.
pub fn write_private(path: &std::path::Path, data: &[u8]) -> io::Result<()> {
    use std::os::unix::fs::OpenOptionsExt;
    let dir = path.parent().ok_or(io::ErrorKind::InvalidInput)?;
    fs::create_dir_all(dir)?;
    let part = path.with_extension("part");
    let _ = fs::remove_file(&part);
    let mut f = fs::OpenOptions::new().write(true).create_new(true).mode(0o600).open(&part)?;
    f.write_all(data)?;
    f.sync_all()?;
    fs::rename(part, path)
}

#[cfg(test)]
mod tests {
    use super::{origin, set_default, set_target, target};

    #[test]
    fn only_private_folders_go() {
        use super::*;
        let dir = env::temp_dir().join(format!("astra-private-{}", std::process::id()));
        let at = dir.join(CONTAINER_FOLDERS);
        let make = |id: &str| fs::create_dir_all(at.join(container_folder(id))).unwrap();
        let there = |id: &str| at.join(container_folder(id)).exists();
        make("before");
        note_folders(&dir).unwrap();
        for id in ["school", "t-open", "forgotten"] { make(id); }
        fs::write(dir.join("Default/Preferences"), r#"{"helium":{"containers":{"used":{"school":{"id":"school"},"t-open":{}}}}}"#).unwrap();
        assert_eq!(delete_private(&dir).unwrap(), ["t-open"]);
        assert!(there("before") && there("school") && !there("t-open") && !there("forgotten"));
        // Without the note, nothing is guessed.
        fs::remove_file(dir.join("astra-folders.json")).unwrap();
        make("forgotten");
        delete_private(&dir).unwrap();
        assert!(there("forgotten"));
        fs::remove_dir_all(dir).unwrap();
    }
    use serde_json::json;

    #[test]
    fn defaults() {
        let mut v = json!({"a": {"x": 1}, "c": 5});
        assert!(set_default(&mut v, &["a", "b"], json!(1)));
        assert!(!set_default(&mut v, &["a", "b"], json!(2)));
        assert!(!set_default(&mut v, &["c", "d"], json!(2)));
        assert_eq!(v, json!({"a": {"x": 1, "b": 1}, "c": 5}));
    }

    #[test]
    fn container_for_new_tabs() {
        let mut v = json!({"a": 1});
        set_target(&mut v, target("x-1"));
        assert_eq!(v, json!({"a": 1, "helium": {"containers": {"enabled": true, "new_tab_target": {"container_id": "x-1"}}}}));
        set_target(&mut v, target("none"));
        assert_eq!(v, json!({"a": 1, "helium": {"containers": {"enabled": true}}}));
    }

    #[test]
    fn origins() {
        assert_eq!(origin("https://Web.WhatsApp.com/x?y"), Some("https://web.whatsapp.com".into()));
        assert_eq!(origin("https://a.b:8443"), Some("https://a.b:8443".into()));
        assert_eq!(origin("http://a.b/"), None);
        assert_eq!(origin("https://user@a.b/"), None);
        assert_eq!(origin("https:///x"), None);
    }
}
