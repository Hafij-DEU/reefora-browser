// SPDX-License-Identifier: GPL-3.0-only
//! A small WhatsApp without a window, for calls while the browser is closed.
//!
//! It is the same browser program with a profile of its own, so to WhatsApp it
//! is one more linked device. It has no ad blocker, no graphics process and no
//! other extensions than ring/, and only runs while WhatsApp is not open in
//! Reefora.

use serde_json::json;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use std::{env, fs, io};

pub const URL: &str = "https://web.whatsapp.com/";
pub const ORIGIN: &str = "https://web.whatsapp.com";
/// The extension in ring/. Its ID comes from the key in its manifest.
pub const EXTENSION: &str = "ohleohgjmpaefgoeemjmcedpfjojbeng";
pub const LOOK_EVERY: Duration = Duration::from_secs(5);
/// Before a start after an end that nobody asked for.
const PAUSE: Duration = Duration::from_secs(60);
/// The memory helper leaves this many MB alone.
const FLOOR_MB: &str = "40";

#[derive(PartialEq, Clone, Copy)]
enum Look {
    Hidden,
    Window,
}

#[derive(Default)]
pub struct Ring {
    child: Option<(Child, Look)>,
    not_before: Option<Instant>,
}

fn profile() -> PathBuf {
    crate::config_home().join("astra-notify/whatsapp")
}

/// The folder of this program, with the browser next to it.
fn library() -> io::Result<PathBuf> {
    Ok(env::current_exe()?.parent().unwrap_or(Path::new("/")).to_path_buf())
}

fn prepare(profile: &Path, library: &Path) -> io::Result<()> {
    let settings = profile.join("Default/Preferences");
    if !settings.exists() {
        let mut off = json!({});
        // The ad blocker is a part of the browser, and takes 50 MB.
        off["blockjmkbacgjkknlgpkjjiijinjdanf"] = json!({"disable_reasons": [1], "state": 0, "location": 5});
        let text = json!({
            "extensions": {"settings": off},
            "credentials_enable_service": false,
            "intl": {"selected_languages": "en-US,en", "accept_languages": "en-US,en"},
            "profile": {"content_settings": {"exceptions": {"notifications": {format!("{ORIGIN}:443,*"): {"setting": 1}}}}},
        });
        crate::write_private(&settings, text.to_string().as_bytes())?;
    }
    let host = json!({
        "name": "io.github.astrabrowser.notify", "description": "Reefora", "type": "stdio",
        "path": library.join("astra-notify"), "allowed_origins": [format!("chrome-extension://{EXTENSION}/")],
    });
    crate::write_private(&profile.join("NativeMessagingHosts/io.github.astrabrowser.notify.json"), host.to_string().as_bytes())
}

impl Ring {
    pub fn any(&self) -> bool {
        self.child.is_some()
    }

    pub fn hidden(&self) -> bool {
        matches!(self.child, Some((_, Look::Hidden)))
    }

    /// Starts or stops the hidden WhatsApp. A window to sign in stays.
    pub fn keep(&mut self, wanted: bool, open: bool) {
        if let Some((child, look)) = &mut self.child {
            if !matches!(child.try_wait(), Ok(None)) {
                if *look == Look::Hidden {
                    self.not_before = Some(Instant::now() + PAUSE);
                }
                self.child = None;
            }
        }
        if !wanted && self.hidden() {
            self.stop();
        }
        if open {
            self.not_before = None;
        }
        if wanted && self.child.is_none() && self.not_before.is_none_or(|t| Instant::now() >= t) {
            self.not_before = Some(Instant::now() + PAUSE);
            if let Err(e) = self.start(Look::Hidden) {
                eprintln!("astra-notify: cannot start WhatsApp: {e}");
            }
        }
    }

    /// Opens the window in which the user links WhatsApp.
    pub fn sign_in(&mut self) -> io::Result<()> {
        self.stop();
        self.not_before = None;
        self.start(Look::Window)
    }

    pub fn stop(&mut self) {
        if let Some((mut child, _)) = self.child.take() {
            // SAFETY: the process is ours and was not waited for yet.
            unsafe {
                libc::kill(child.id() as i32, libc::SIGTERM);
            }
            for _ in 0..50 {
                if !matches!(child.try_wait(), Ok(None)) {
                    return;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    /// Stops it, and deletes its profile with the sign-in.
    pub fn forget(&mut self) -> io::Result<()> {
        self.stop();
        // Its last processes can still write for a moment. The folder has to be
        // gone three times, because they could make it again.
        let (mut gone, mut last) = (0, Ok(()));
        for _ in 0..50 {
            last = match fs::remove_dir_all(profile()) {
                Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e),
                _ => Ok(()),
            };
            gone = if last.is_ok() { gone + 1 } else { 0 };
            if gone == 3 {
                break;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        last
    }

    fn start(&mut self, look: Look) -> io::Result<()> {
        let (profile, library) = (profile(), library()?);
        prepare(&profile, &library)?;
        let ring = library.join("ring");
        let mut c = Command::new(library.join("astra-browser"));
        c.arg(format!("--user-data-dir={}", profile.display()))
            .arg(format!("--load-extension={}", ring.display()))
            .arg(format!("--disable-extensions-except={}", ring.display()))
            .args([
                "--password-store=basic",
                "--no-first-run",
                "--no-default-browser-check",
                "--class=astra-browser",
                "--renderer-process-limit=1",
                "--disable-background-networking",
                "--disable-features=SpareRendererForSitePerProcess,Translate,OptimizationHints,MediaRouter",
            ]);
        if look == Look::Hidden {
            c.args(["--ozone-platform=headless", "--disable-gpu", "--in-process-gpu", "--js-flags=--optimize-for-size"]);
            c.arg(format!("--app={URL}#astra"));
        } else {
            c.arg(format!("--app={URL}"));
        }
        c.env("LANGUAGE", "en_US").current_dir("/").stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        // SAFETY: prctl is safe between fork and exec. It must not outlive us.
        unsafe {
            c.pre_exec(|| {
                libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGTERM);
                Ok(())
            });
        }
        let child = c.spawn()?;
        if look == Look::Hidden {
            let helper = Command::new(library.join("astra-memory"))
                .args([&child.id().to_string(), FLOOR_MB])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn();
            if let Ok(mut helper) = helper {
                std::thread::spawn(move || helper.wait());
            }
        }
        self.child = Some((child, look));
        Ok(())
    }
}
