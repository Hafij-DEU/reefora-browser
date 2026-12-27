// SPDX-License-Identifier: GPL-3.0-only
//! What a push message says, and showing it on the desktop.

use crate::browser;
use serde_json::Value;
use std::collections::HashMap;
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::thread;
use zbus::blocking::{Connection, Proxy};

#[derive(Debug, PartialEq)]
pub enum Message {
    Show { tag: String, title: String, body: String, call: bool },
    Close { tag: String },
}

fn text(v: &Value) -> Option<String> {
    let s: String = v.as_str()?.chars().filter(|c| !c.is_control() || *c == '\n').take(300).collect();
    (!s.trim().is_empty()).then_some(s)
}

/// Turns the data of a push message into a notification.
pub fn read(site: &str, data: Option<&[u8]>) -> Message {
    let json: Value = data.and_then(|d| serde_json::from_slice(d).ok()).unwrap_or(Value::Null);

    // WhatsApp's calls.
    let call_tag = || format!("call-{}", json["call_id"].as_str().unwrap_or(""));
    match json["nt"].as_str() {
        Some(kind @ ("voip_call_offer_1on1" | "voip_call_offer_group")) => {
            let who = text(&json["from_username"])
                .or_else(|| text(&json["from_pn"]).map(|n| match n.split(['@', ':']).next() {
                    Some(n) if n.bytes().all(|b| b.is_ascii_digit()) => format!("+{n}"),
                    _ => n,
                }))
                .unwrap_or_else(|| "someone".into());
            let group = if kind.ends_with("group") { "group " } else { "" };
            let video = json["video_call"] == "1" || json["video_call"] == true;
            return Message::Show {
                tag: call_tag(),
                title: format!("{who} is calling"),
                body: format!("{site}, {group}{} call. Click to open and answer.", if video { "video" } else { "voice" }),
                call: true,
            };
        }
        Some("call_terminate") => return Message::Close { tag: call_tag() },
        _ => {}
    }

    let n = if json["notification"].is_object() { &json["notification"] } else { &json };
    let title = text(&n["title"]);
    let body = text(&n["body"]).or_else(|| text(&n["message"]));
    Message::Show {
        tag: String::new(),
        body: match (&title, body) {
            (_, Some(body)) => body,
            (Some(_), None) => String::new(),
            (None, None) => "Something new. Click to open.".into(),
        },
        title: title.unwrap_or_else(|| site.to_owned()),
        call: false,
    }
}

/// A notification that a page made itself.
pub fn from_page(title: &str, body: &str, tag: &str) -> Message {
    let clean = |t: &str| text(&Value::from(t)).unwrap_or_default();
    let all = format!("{title} {body}").to_lowercase();
    Message::Show {
        tag: tag.to_owned(),
        title: clean(title),
        body: clean(body),
        call: all.contains("incoming") && all.contains("call") || all.contains("is calling"),
    }
}

type Shown = Arc<Mutex<HashMap<u32, String>>>;

/// Connects to the desktop only when there is something to show.
#[derive(Default)]
pub struct Notifier {
    proxy: Option<Proxy<'static>>,
    /// Address to open, for each notification on screen.
    shown: Shown,
    ids: HashMap<(String, String), u32>,
}

impl Notifier {
    fn proxy(&mut self) -> zbus::Result<Proxy<'static>> {
        if let Some(p) = &self.proxy {
            return Ok(p.clone());
        }
        let bus = Connection::session()?;
        let name = "org.freedesktop.Notifications";
        let proxy = Proxy::new(&bus, name, "/org/freedesktop/Notifications", name)?;
        let mut clicks = proxy.receive_all_signals()?;
        let shown = self.shown.clone();
        thread::spawn(move || {
            for signal in &mut clicks {
                let header = signal.header();
                match header.member().map(|m| m.as_str()) {
                    Some("ActionInvoked") => {
                        let Ok((id, _)) = signal.body().deserialize::<(u32, String)>() else { continue };
                        if let Some(url) = shown.lock().unwrap().remove(&id) {
                            open(&url);
                        }
                    }
                    Some("NotificationClosed") => {
                        let Ok((id, _)) = signal.body().deserialize::<(u32, u32)>() else { continue };
                        shown.lock().unwrap().remove(&id);
                    }
                    _ => {}
                }
            }
        });
        self.proxy = Some(proxy.clone());
        Ok(proxy)
    }

    pub fn handle(&mut self, url: &str, icon: &str, message: Message) {
        // The desktop may have been restarted: try with a new connection too.
        for _ in 0..2 {
            match self.try_handle(url, icon, &message) {
                Ok(()) => return,
                Err(e) => eprintln!("astra-notify: {e}"),
            }
            self.proxy = None;
        }
    }

    fn try_handle(&mut self, url: &str, icon: &str, message: &Message) -> zbus::Result<()> {
        let proxy = self.proxy()?;
        match message {
            Message::Close { tag } => {
                if let Some(id) = self.ids.remove(&(url.to_owned(), tag.clone())) {
                    proxy.call::<_, _, ()>("CloseNotification", &(id,))?;
                }
            }
            Message::Show { tag, title, body, call } => {
                let key = (url.to_owned(), tag.clone());
                let old = self.ids.get(&key).copied().unwrap_or(0);
                let mut hints: HashMap<&str, zbus::zvariant::Value> = HashMap::new();
                hints.insert("desktop-entry", "astra-browser".into());
                hints.insert("urgency", (if *call { 2u8 } else { 1 }).into());
                hints.insert("category", (if *call { "call.incoming" } else { "im.received" }).into());
                hints.insert(
                    "sound-name",
                    (if *call { "phone-incoming-call" } else { "message-new-instant" }).into(),
                );
                let actions = ["default", "Open", "open", if *call { "Answer" } else { "Open" }];
                let body = body.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;");
                let timeout = if *call { 0i32 } else { -1 };
                let id: u32 = proxy.call(
                    "Notify",
                    &("Reefora Browser", old, icon, title, body, &actions[..], hints, timeout),
                )?;
                self.shown.lock().unwrap().insert(id, url.to_owned());
                if self.ids.len() > 100 {
                    self.ids.clear();
                }
                self.ids.insert(key, id);
            }
        }
        Ok(())
    }
}

/// What to start the browser with: the website's app if the user made one, or
/// else its address, for a tab.
fn target(url: &str, apps: &[String]) -> String {
    let site = crate::origin(url);
    match apps.iter().find(|a| site.is_some() && crate::origin(a) == site) {
        Some(app) => format!("--app={app}"),
        None => url.to_owned(),
    }
}

fn open(url: &str) {
    let child = Command::new(browser())
        .arg(target(url, &crate::apps::list()))
        .current_dir(crate::home())
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn();
    match child {
        // Somebody has to wait for it, or it stays as a zombie.
        Ok(mut c) => drop(thread::spawn(move || c.wait())),
        Err(e) => eprintln!("astra-notify: cannot start the browser: {e}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn show(data: &str) -> (String, String, bool) {
        match read("Site", Some(data.as_bytes())) {
            Message::Show { title, body, call, .. } => (title, body, call),
            m => panic!("{m:?}"),
        }
    }

    #[test]
    fn whatsapp_calls() {
        let (title, body, call) = show(r#"{"nt":"voip_call_offer_1on1","call_id":"A","from_username":"Ada","video_call":"1"}"#);
        assert_eq!((title.as_str(), call), ("Ada is calling", true));
        assert!(body.contains("video call"));
        let (title, ..) = show(r#"{"nt":"voip_call_offer_group","from_pn":"4915@s.whatsapp.net"}"#);
        assert_eq!(title, "+4915 is calling");
        assert_eq!(
            read("Site", Some(br#"{"nt":"call_terminate","call_id":"A"}"#)),
            Message::Close { tag: "call-A".into() }
        );
    }

    #[test]
    fn page_notifications() {
        let call = |t, b| matches!(from_page(t, b, "x"), Message::Show { call: true, .. });
        assert!(call("Ada", "Incoming voice call"));
        assert!(call("Incoming video call from Ada", ""));
        assert!(!call("Ada", "call me later"));
        assert!(!call("Ada", "Missed voice call"));
    }

    #[test]
    fn app_or_tab() {
        let apps = ["https://a.b/start".to_owned()];
        assert_eq!(target("https://a.b/", &apps), "--app=https://a.b/start");
        assert_eq!(target("https://c.d/", &apps), "https://c.d/");
        assert_eq!(target("https://a.b/", &[]), "https://a.b/");
    }

    #[test]
    fn other_messages() {
        assert_eq!(show(r#"{"title":"T","body":"B"}"#), ("T".into(), "B".into(), false));
        assert_eq!(show(r#"{"web_push":8030,"notification":{"title":"T"}}"#).0, "T");
        assert_eq!(show("not json").0, "Site");
        assert!(matches!(read("Site", None), Message::Show { title, .. } if title == "Site"));
    }
}
