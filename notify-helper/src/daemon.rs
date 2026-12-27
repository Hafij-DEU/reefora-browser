// SPDX-License-Identifier: GPL-3.0-only
//! The program in the background: one thread that sleeps until the push
//! service or the browser has something to say.

use crate::crypto::{b64, random, unb64, Keys};
use crate::notify::{self, Notifier};
use crate::push::Connection;
use crate::ring::{self, Ring};
use crate::{config_home, origin, socket_path, write_private};
use serde_json::{json, Value};
use std::io::{self, BufRead, BufReader, Write};
use std::os::fd::{AsRawFd, RawFd};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::time::{Duration, Instant, SystemTime};
use std::{env, fs};

const PING_EVERY: Duration = Duration::from_secs(300);
const PONG_WITHIN: Duration = Duration::from_secs(30);
/// How often to look whether the computer was asleep.
const LONGEST_WAIT: Duration = Duration::from_secs(60);

fn state_file() -> PathBuf {
    config_home().join("astra-notify/state.json")
}

fn autostart_file() -> PathBuf {
    config_home().join("autostart/astra-notify.desktop")
}

fn load() -> Value {
    let state = fs::read(state_file()).ok().and_then(|t| serde_json::from_slice(&t).ok());
    state.filter(|s: &Value| s["sites"].is_array()).unwrap_or_else(|| json!({"uaid": "", "sites": []}))
}

/// What the browser may know: not the private keys.
fn public(site: &Value) -> Value {
    json!({
        "origin": site["origin"], "url": site["url"], "name": site["name"],
        "endpoint": site["endpoint"], "key": site["key"],
        "p256dh": site["public"], "auth": site["auth"],
    })
}

/// Whether there is something to do for the daemon.
pub fn needed() -> bool {
    let state = load();
    state["sites"].as_array().is_some_and(|s| !s.is_empty()) || state["ring"].is_string()
}

struct Daemon {
    state: Value,
    connection: Option<Connection>,
    ready: bool,
    retry_at: Instant,
    failures: u32,
    ping_at: Instant,
    /// When the answer to a ping or greeting is overdue.
    overdue: Option<Instant>,
    /// The browser, waiting for the address of a new website.
    waiting: Vec<(String, UnixStream)>,
    open_sites: Vec<String>,
    notifier: Notifier,
    ring: Ring,
}

pub fn run() -> io::Result<()> {
    let path = socket_path().ok_or_else(|| io::Error::other("XDG_RUNTIME_DIR is not set"))?;
    if UnixStream::connect(&path).is_ok() {
        return Ok(()); // It already runs.
    }
    let _ = fs::remove_file(&path);
    let listener = UnixListener::bind(&path)?;
    let now = Instant::now();
    let mut d = Daemon {
        state: load(),
        connection: None,
        ready: false,
        retry_at: now,
        failures: 0,
        ping_at: now,
        overdue: None,
        waiting: Vec::new(),
        open_sites: Vec::new(),
        notifier: Notifier::default(),
        ring: Ring::default(),
    };
    // Started by the browser for its first website: that one comes in a moment.
    let grace = now + Duration::from_secs(30);
    let result = d.serve(&listener, grace);
    let _ = fs::remove_file(path);
    result
}

fn wait(fds: &[RawFd], timeout: Duration) -> Vec<bool> {
    let mut polls: Vec<libc::pollfd> =
        fds.iter().map(|&fd| libc::pollfd { fd, events: libc::POLLIN, revents: 0 }).collect();
    // SAFETY: the pointer and the length describe a live array.
    unsafe {
        libc::poll(polls.as_mut_ptr(), polls.len() as _, timeout.as_millis() as libc::c_int + 1);
    }
    polls.iter().map(|p| p.revents != 0).collect()
}

/// Whether the browser runs: its profile has a link named after its process.
fn browser_runs() -> bool {
    let lock = env::var_os("ASTRA_PROFILE")
        .map(PathBuf::from)
        .unwrap_or_else(|| config_home().join("astra-browser"))
        .join("SingletonLock");
    fs::read_link(lock).ok().is_some_and(|t| {
        let pid = t.to_string_lossy().rsplit('-').next().unwrap_or("").to_owned();
        !pid.is_empty() && fs::metadata(format!("/proc/{pid}")).is_ok()
    })
}

fn uuid() -> String {
    let mut r = random::<16>();
    r[6] = r[6] & 0x0f | 0x40;
    r[8] = r[8] & 0x3f | 0x80;
    let h: String = r.iter().map(|b| format!("{b:02x}")).collect();
    format!("{}-{}-{}-{}-{}", &h[..8], &h[8..12], &h[12..16], &h[16..20], &h[20..])
}

impl Daemon {
    fn sites(&mut self) -> &mut Vec<Value> {
        self.state["sites"].as_array_mut().unwrap()
    }

    fn serve(&mut self, listener: &UnixListener, grace: Instant) -> io::Result<()> {
        loop {
            let now = Instant::now();
            self.watch_ring();
            let idle = self.sites().is_empty() && !self.state["ring"].is_string();
            if idle && now > grace {
                return Ok(()); // Nothing to wait for.
            }
            if self.connection.is_none() && !self.sites().is_empty() && now >= self.retry_at {
                if let Err(e) = self.connect() {
                    self.lost(e);
                }
            }
            if self.overdue.is_some_and(|t| now > t) {
                self.lost(io::ErrorKind::TimedOut.into());
            }
            if self.ready && now >= self.ping_at {
                self.ping_at = now + PING_EVERY;
                self.overdue = Some(now + PONG_WITHIN);
                if let Err(e) = self.connection.as_mut().unwrap().ping() {
                    self.lost(e);
                }
            }

            let empty = self.sites().is_empty();
            let mut fds = vec![listener.as_raw_fd()];
            let mut until = now + if self.state["ring"].is_string() { ring::LOOK_EVERY } else { LONGEST_WAIT };
            match &self.connection {
                Some(c) => {
                    fds.push(c.fd());
                    until = until.min(self.overdue.unwrap_or(until));
                    if self.ready {
                        until = until.min(self.ping_at);
                    }
                }
                None if !empty => until = until.min(self.retry_at),
                None if idle => until = until.min(grace),
                None => {}
            }
            if idle {
                until = until.min(grace.max(now + Duration::from_secs(1)));
            }
            let clock = SystemTime::now();
            let events = wait(&fds, until.saturating_duration_since(now));
            let slept = clock.elapsed().unwrap_or_default().saturating_sub(now.elapsed());
            if slept > Duration::from_secs(20) {
                // The computer was asleep, and the connection is likely dead.
                self.failures = 0;
                self.lost(io::ErrorKind::TimedOut.into());
                self.retry_at = Instant::now() + Duration::from_secs(3);
                continue;
            }
            if events.get(1) == Some(&true) {
                if let Err(e) = self.receive() {
                    self.lost(e);
                }
            }
            if events[0] {
                if let Ok((stream, _)) = listener.accept() {
                    if let Err(e) = self.request(stream) {
                        eprintln!("astra-notify: {e}");
                    }
                }
            }
        }
    }

    fn save(&self) -> io::Result<()> {
        write_private(&state_file(), self.state.to_string().as_bytes())?;
        if self.state["sites"].as_array().is_some_and(|s| !s.is_empty()) || self.state["ring"].is_string() {
            let program = env::current_exe()?;
            let program = program.to_string_lossy();
            let text = format!(
                "[Desktop Entry]\nType=Application\nName=Reefora website notifications\nComment=Shows notifications of the websites you picked while Reefora Browser is closed\nExec=\"{program}\" daemon\nTryExec={program}\nIcon=astra-browser\nNoDisplay=true\n"
            );
            write_private(&autostart_file(), text.as_bytes())
        } else {
            let _ = fs::remove_file(autostart_file());
            Ok(())
        }
    }

    // The push service

    fn connect(&mut self) -> io::Result<()> {
        let mut c = Connection::open()?;
        let mut hello = json!({"messageType": "hello", "use_webpush": true, "broadcasts": {}});
        if self.state["uaid"] != "" {
            hello["uaid"] = self.state["uaid"].clone();
        }
        c.send(&hello)?;
        self.connection = Some(c);
        self.ready = false;
        self.overdue = Some(Instant::now() + PONG_WITHIN);
        // The answer can already be in the buffer, where poll() does not see it.
        self.receive()
    }

    fn lost(&mut self, e: io::Error) {
        eprintln!("astra-notify: connection lost: {e}");
        self.connection = None;
        self.ready = false;
        self.overdue = None;
        self.retry_at = Instant::now() + Duration::from_secs((5 << self.failures.min(6)).min(300));
        self.failures += 1;
    }

    fn register(&mut self, channel: &str) -> io::Result<()> {
        let Some(site) = self.sites().iter().find(|s| s["channel"] == channel) else { return Ok(()) };
        let mut message = json!({"messageType": "register", "channelID": channel});
        if site["key"] != "" {
            message["key"] = site["key"].clone();
        }
        match &mut self.connection {
            Some(c) if self.ready => c.send(&message),
            _ => Ok(()), // After the greeting.
        }
    }

    fn receive(&mut self) -> io::Result<()> {
        while let Some(message) = match &mut self.connection {
            Some(c) => c.receive()?,
            None => None,
        } {
            self.overdue = None;
            match message["messageType"].as_str() {
                Some("hello") => self.greeted(&message)?,
                Some("register") => self.registered(&message)?,
                Some("notification") => self.pushed(&message)?,
                _ => {}
            }
        }
        Ok(())
    }

    fn greeted(&mut self, message: &Value) -> io::Result<()> {
        if message["status"] != 200 {
            return Err(io::Error::other(format!("refused: {message}")));
        }
        self.failures = 0;
        self.ready = true;
        self.ping_at = Instant::now() + PING_EVERY;
        if message["uaid"] != self.state["uaid"] {
            // The service forgot us, and with us the addresses it gave out.
            // Those websites ask for a new one at the next visit.
            self.state["uaid"] = message["uaid"].clone();
            self.sites().retain(|s| s["endpoint"] == "");
            self.save()?;
        }
        let new: Vec<String> = self.sites().iter().filter(|s| s["endpoint"] == "")
            .filter_map(|s| s["channel"].as_str().map(str::to_owned)).collect();
        for channel in new {
            self.register(&channel)?;
        }
        Ok(())
    }

    fn registered(&mut self, message: &Value) -> io::Result<()> {
        let Some(at) = self.sites().iter().position(|s| s["channel"] == message["channelID"]) else {
            return Ok(());
        };
        let reply = if message["status"] == 200 && message["pushEndpoint"].is_string() {
            self.sites()[at]["endpoint"] = message["pushEndpoint"].clone();
            json!({"ok": true, "site": public(&self.sites()[at])})
        } else {
            self.sites().remove(at);
            json!({"ok": false, "error": format!("the push service answered {}", message["status"])})
        };
        self.save()?;
        let channel = message["channelID"].as_str().unwrap_or("");
        self.waiting.retain_mut(|(c, stream)| {
            if c == channel {
                let _ = writeln!(stream, "{reply}");
            }
            c != channel
        });
        Ok(())
    }

    fn pushed(&mut self, message: &Value) -> io::Result<()> {
        let ack = json!({"messageType": "ack", "updates": [
            {"channelID": message["channelID"], "version": message["version"], "code": 100}]});
        if let Some(c) = &mut self.connection {
            c.send(&ack)?;
        }
        let Some(site) = self.sites().iter().find(|s| s["channel"] == message["channelID"]).cloned() else {
            return Ok(());
        };
        let text = |name: &str| site[name].as_str().unwrap_or("").to_owned();
        if self.is_open(&text("origin")) {
            return Ok(()); // The open page shows it by itself.
        }
        if text("origin") == ring::ORIGIN && self.ring.hidden() {
            return Ok(()); // So does the hidden one, and it knows more.
        }
        let data = message["data"].as_str().and_then(unb64)
            .and_then(|body| Keys::load(&text("secret"), &text("auth"))?.decrypt(&body));
        let content = notify::read(&text("name"), data.as_deref());
        self.notifier.handle(&text("url"), &text("icon"), content);
        Ok(())
    }

    // WhatsApp without a window

    fn is_open(&self, origin: &str) -> bool {
        browser_runs() && self.open_sites.iter().any(|o| o == origin)
    }

    fn watch_ring(&mut self) {
        let on = self.state["ring"] == "on";
        if on || self.ring.any() {
            let open = self.is_open(ring::ORIGIN);
            self.ring.keep(on && !open, open);
        }
    }

    fn ring_request(&mut self, request: &Value) -> io::Result<()> {
        let text = |name: &str| request[name].as_str().unwrap_or("").to_owned();
        match request["cmd"].as_str() {
            Some("ring") if request["on"] == true => {
                if self.state["ring"] != "on" {
                    self.state["ring"] = json!("signin");
                    self.save()?;
                    self.ring.sign_in()?;
                }
            }
            Some("ring") => {
                self.state.as_object_mut().unwrap().remove("ring");
                self.save()?;
                self.ring.forget()?;
            }
            // Turned off in the meantime.
            _ if !self.state["ring"].is_string() => {}
            Some("ring-state") => {
                let signed_in = request["signedIn"] == true;
                if signed_in && self.state["ring"] != "on" {
                    self.state["ring"] = json!("on");
                    self.save()?;
                } else if !signed_in && self.state["ring"] == "on" {
                    self.state["ring"] = json!("signin");
                    self.save()?;
                    self.ring.stop();
                    self.notifier.handle(ring::URL, &crate::apps::icon(ring::URL), notify::Message::Show {
                        tag: "ring-state".into(),
                        title: "WhatsApp calls are off".into(),
                        body: "WhatsApp signed out here. Turn calls on again on Reefora's Notifications page.".into(),
                        call: false,
                    });
                }
            }
            Some("ring-show") if !self.is_open(ring::ORIGIN) => {
                let message = notify::from_page(&text("title"), &text("body"), &text("tag"));
                self.notifier.handle(ring::URL, &crate::apps::icon(ring::URL), message);
            }
            Some("ring-close") => {
                self.notifier.handle(ring::URL, "", notify::Message::Close { tag: text("tag") });
            }
            _ => {}
        }
        Ok(())
    }

    // The browser

    fn request(&mut self, stream: UnixStream) -> io::Result<()> {
        stream.set_read_timeout(Some(Duration::from_secs(2)))?;
        let mut line = String::new();
        BufReader::new(&stream).read_line(&mut line)?;
        let request: Value = serde_json::from_str(&line)?;
        let mut stream = stream;
        match request["cmd"].as_str() {
            Some("subscribe") => return self.subscribe(&request, stream),
            Some("unsubscribe") => {
                let origin = request["origin"].clone();
                let gone: Vec<Value> = self.sites().iter().filter(|s| s["origin"] == origin).cloned().collect();
                self.sites().retain(|s| s["origin"] != origin);
                self.save()?;
                for site in gone {
                    if let Some(c) = self.connection.as_mut().filter(|_| self.ready) {
                        c.send(&json!({"messageType": "unregister", "channelID": site["channel"], "code": 200}))?;
                    }
                }
            }
            Some(cmd) if cmd.starts_with("ring") => self.ring_request(&request)?,
            Some("open") => {
                self.open_sites = request["origins"].as_array().into_iter().flatten()
                    .filter_map(|o| o.as_str().map(str::to_owned)).collect();
            }
            _ => {}
        }
        let sites: Vec<Value> = self.sites().iter().map(public).collect();
        writeln!(stream, "{}", json!({"ok": true, "sites": sites, "ring": self.state["ring"]}))
    }

    fn subscribe(&mut self, request: &Value, mut stream: UnixStream) -> io::Result<()> {
        let url = request["url"].as_str().unwrap_or("");
        let Some(origin) = origin(url) else {
            return writeln!(stream, "{}", json!({"ok": false, "error": "not a secure website"}));
        };
        let key = request["key"].as_str().unwrap_or("");
        if let Some(site) = self.sites().iter().find(|s| s["origin"] == *origin && s["key"] == key && s["endpoint"] != "") {
            let reply = json!({"ok": true, "site": public(site)});
            return writeln!(stream, "{reply}");
        }
        let keys = Keys::new();
        let channel = uuid();
        self.sites().retain(|s| s["origin"] != *origin);
        self.sites().push(json!({
            "origin": origin, "url": url, "name": request["name"], "icon": crate::apps::icon(url),
            "key": key, "channel": channel, "endpoint": "",
            "secret": keys.secret(), "public": b64(&keys.public()), "auth": b64(&keys.auth),
        }));
        self.waiting.push((channel.clone(), stream));
        if self.connection.is_none() {
            self.retry_at = Instant::now();
        }
        self.register(&channel)
    }
}
