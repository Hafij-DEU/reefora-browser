// SPDX-License-Identifier: GPL-3.0-only
//! Websites as apps: a launcher entry that opens the site in its own window.

use crate::{browser, data_home, origin};
use serde_json::{json, Value};
use std::{fs, io, path::PathBuf};

fn bad(text: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, text)
}

fn folder() -> PathBuf {
    data_home().join("applications")
}

fn icons() -> PathBuf {
    data_home().join("astra-browser/app-icons")
}

/// A stable file name for an address.
fn id(url: &str) -> String {
    let hash = url.bytes().fold(0xcbf2_9ce4_8422_2325_u64, |h, b| {
        (h ^ u64::from(b)).wrapping_mul(0x100_0000_01b3)
    });
    let host = origin(url).unwrap_or_default().replace("https://", "").replace(':', "-");
    format!("astra-app-{host}-{hash:016x}")
}

/// The icon of the app for this address, or the browser's.
pub fn icon(url: &str) -> String {
    let path = icons().join(format!("{}.png", id(url)));
    if path.is_file() {
        path.to_string_lossy().into_owned()
    } else {
        "astra-browser".into()
    }
}

fn valid_url(url: &str) -> bool {
    origin(url).is_some()
        && url.len() < 2000
        && url.bytes().all(|b| b.is_ascii_graphic() && !b"\"'`\\<>".contains(&b))
}

/// The app_id that Chromium gives the window of "--app=URL" in the first profile.
fn window_class(url: &str) -> String {
    let rest = url.trim_start_matches("https://").split(['?', '#']).next().unwrap_or("");
    let (host, path) = rest.split_once('/').unwrap_or((rest, ""));
    let host = host.split(':').next().unwrap_or("");
    format!("chrome-{host}__{}-Default", path.replace('/', "_"))
}

fn entry(url: &str, name: &str, icon: &str) -> String {
    let name: String = name.chars().filter(|c| !c.is_control()).take(60).collect();
    let name = name.trim().replace('\\', "\\\\");
    format!(
        "[Desktop Entry]\nVersion=1.0\nType=Application\nName={name}\nComment=Opens in its own window with Reefora Browser\nExec={} \"--app={}\"\nIcon={icon}\nTerminal=false\nStartupNotify=true\nStartupWMClass={}\nCategories=Network;\nX-Astra-Url={url}\n",
        browser(),
        url.replace('$', "\\\\$").replace('%', "%%"),
        window_class(url),
    )
}

pub fn list() -> Vec<String> {
    let mut urls: Vec<String> = fs::read_dir(folder())
        .into_iter()
        .flatten()
        .flatten()
        .filter(|f| f.file_name().to_string_lossy().starts_with("astra-app-"))
        .filter_map(|f| fs::read_to_string(f.path()).ok())
        .filter_map(|t| t.lines().find_map(|l| l.strip_prefix("X-Astra-Url=").map(str::to_owned)))
        .collect();
    urls.sort();
    urls
}

pub fn add(request: &Value) -> io::Result<Value> {
    let url = request["url"].as_str().unwrap_or("");
    let name = request["name"].as_str().unwrap_or("").trim();
    if !valid_url(url) || name.is_empty() {
        return Err(bad("this page cannot become an app"));
    }
    let id = id(url);
    let mut icon = "astra-browser".to_owned();
    if let Some(data) = request["icon"].as_str() {
        use base64::{engine::general_purpose::STANDARD, Engine};
        let png = STANDARD.decode(data).map_err(|_| bad("bad icon"))?;
        if !png.starts_with(b"\x89PNG\r\n\x1a\n") {
            return Err(bad("bad icon"));
        }
        let path = icons().join(format!("{id}.png"));
        fs::create_dir_all(icons())?;
        fs::write(&path, png)?;
        icon = path.to_string_lossy().into_owned();
    }
    fs::create_dir_all(folder())?;
    let path = folder().join(format!("{id}.desktop"));
    let part = path.with_extension("part");
    fs::write(&part, entry(url, name, &icon))?;
    fs::rename(part, path)?;
    Ok(json!({"ok": true, "apps": list()}))
}

pub fn remove(request: &Value) -> io::Result<Value> {
    let url = request["url"].as_str().unwrap_or("");
    if !valid_url(url) {
        return Err(bad("bad address"));
    }
    let id = id(url);
    match fs::remove_file(folder().join(format!("{id}.desktop"))) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e),
        _ => {}
    }
    let _ = fs::remove_file(icons().join(format!("{id}.png")));
    Ok(json!({"ok": true, "apps": list()}))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn entries_cannot_be_broken_out_of() {
        assert!(valid_url("https://web.whatsapp.com/"));
        for url in ["javascript:x", "https://a.b/\nExec=x", "https://a.b/\" x", "https://a.b/`x`", "file:///x"] {
            assert!(!valid_url(url), "{url}");
        }
        let text = entry("https://a.b/c?x=%20$y", "Evil\nExec=rm\\", "i");
        assert!(text.contains("Name=EvilExec=rm\\\\\n"));
        assert!(text.contains("\"--app=https://a.b/c?x=%%20\\\\$y\"\n"));
        assert_eq!(text.lines().filter(|l| l.starts_with("Exec=")).count(), 1);
    }

    #[test]
    fn names_differ_by_address() {
        assert_ne!(id("https://a.b/"), id("https://a.b/c"));
        assert!(id("https://a.b:81/").starts_with("astra-app-a.b-81-"));
    }
}
