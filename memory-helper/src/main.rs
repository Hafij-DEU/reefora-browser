// SPDX-License-Identifier: GPL-3.0-only
//! Keeps the browser's rarely used memory compressed.
//!
//! usage: astra-memory PID [MB]
//!
//! MB is for a browser without a window: nobody sees it wait, so it is asked for
//! more, down to that size.
//!
//! Every few seconds it asks the kernel to take a small share of the coldest
//! memory of the browser's control group, which then goes to zram. When the
//! browser had to wait for memory in the meantime, the share gets smaller, so
//! the pages in use stay in RAM. It ends with the browser.
//!
//! PID is the main process. A few seconds after its start the browser moves
//! itself to a control group of its own, app-NAME-PID.scope. Only that one is
//! touched: before, it can be in the group of a terminal, for example.

use std::{env, fs, path::{Path, PathBuf}, process::ExitCode, thread, time::Duration};

const INTERVAL: Duration = Duration::from_secs(3);
/// Waiting for memory that is accepted, as a share of the interval.
const TARGET: f64 = 0.001;
const TARGET_UNSEEN: f64 = 0.03;
const MAX_SHARE: f64 = 0.04;
const MIN_SHARE: f64 = 0.0005;
/// Below this many MB the browser is left alone.
const FLOOR: u64 = 150;
/// The same for the notification service, in bytes.
const SERVICE_FLOOR: u64 = 8 << 20;
/// Swap that must stay free for the rest of the system.
const SWAP_RESERVE: u64 = 1 << 30;

/// The share of memory to ask for next, from how long the browser waited.
fn next_share(share: f64, waited: f64, target: f64) -> f64 {
    let next = if waited > target {
        share * (target / waited).clamp(0.1, 0.5)
    } else {
        share * 1.25
    };
    next.clamp(MIN_SHARE, MAX_SHARE)
}

/// Total microseconds in which some task waited, from a memory.pressure file.
fn waited_micros(text: &str) -> Option<u64> {
    let line = text.lines().find(|l| l.starts_with("some "))?;
    line.split_once("total=")?.1.trim().parse().ok()
}

/// A field of /proc/meminfo in bytes.
fn meminfo(text: &str, field: &str) -> Option<u64> {
    let line = text.lines().find(|l| l.starts_with(field))?;
    Some(line.split_whitespace().nth(1)?.parse::<u64>().ok()? << 10)
}

/// Swapping to a disk would make the browser slow, so only zram counts.
fn swaps_to_zram(swaps: &str) -> bool {
    swaps
        .lines()
        .skip(1)
        .filter_map(|l| {
            let mut f = l.split_whitespace();
            Some((f.next()?.contains("zram"), f.nth(3)?.parse::<i64>().ok()?))
        })
        .max_by_key(|&(_, priority)| priority)
        .is_some_and(|(zram, _)| zram)
}

/// The browser's own control group, from its /proc/PID/cgroup file.
fn own_group(text: &str, pid: u32) -> Option<PathBuf> {
    let path = text.lines().find_map(|l| l.strip_prefix("0::/"))?;
    let name = path.rsplit('/').next()?;
    (name.starts_with("app-") && name.ends_with(&format!("-{pid}.scope")))
        .then(|| Path::new("/sys/fs/cgroup").join(path))
}

/// The group of the notification service, from its /proc/PID/cgroup file. The
/// browser without a window starts there, so what it loads in its first moments
/// stays counted there.
fn service_group(text: &str) -> Option<PathBuf> {
    let path = text.lines().find_map(|l| l.strip_prefix("0::/"))?;
    let name = path.rsplit('/').next()?;
    (name.starts_with("app-") && name.contains("astra") && name.contains("notify")).then(|| Path::new("/sys/fs/cgroup").join(path))
}

/// Asks for a share of a group's memory, unless it is small.
fn squeeze(group: &Path, share: f64, floor: u64) {
    let current = read(&group.join("memory.current")).and_then(|t| t.trim().parse().ok()).unwrap_or(0);
    if current >= floor {
        // Fails when there was not enough cold memory, which is fine.
        let _ = fs::write(group.join("memory.reclaim"), format!("{} swappiness=180", (current as f64 * share) as u64));
    }
}

fn read(path: &Path) -> Option<String> {
    fs::read_to_string(path).ok()
}

fn main() -> ExitCode {
    let unseen = env::args().nth(2).and_then(|a| a.parse::<u64>().ok());
    let floor = unseen.unwrap_or(FLOOR) << 20;
    let target = if unseen.is_some() { TARGET_UNSEEN } else { TARGET };
    let Some(pid) = env::args().nth(1).and_then(|a| a.parse::<u32>().ok()) else {
        eprintln!("usage: astra-memory PID [MB]");
        return ExitCode::from(2);
    };
    let cgroup_file = PathBuf::from(format!("/proc/{pid}/cgroup"));
    let service = unseen.and_then(|_| service_group(&read(Path::new("/proc/self/cgroup"))?));
    let mut share = 0.01;
    let mut before = None;
    loop {
        thread::sleep(INTERVAL);
        let Some(text) = read(&cgroup_file) else {
            // The browser is closed: what private tabs have stored goes too.
            if let (Some(profile), Ok(me)) = (env::var_os("ASTRA_TIDY"), env::current_exe()) {
                let _ = std::process::Command::new(me.with_file_name("astra-notify")).arg("tidy").arg(profile).status();
            }
            return ExitCode::SUCCESS;
        };
        let Some(group) = own_group(&text, pid) else {
            continue;
        };
        let Some(pressure) = read(&group.join("memory.pressure")) else {
            continue;
        };
        let Some(now) = waited_micros(&pressure) else {
            eprintln!("astra-memory: the kernel does not report memory pressure");
            return ExitCode::FAILURE;
        };
        if let Some(before) = before.replace(now) {
            let waited = now.saturating_sub(before) as f64 / INTERVAL.as_micros() as f64;
            share = next_share(share, waited, target);
        }
        let free = read(Path::new("/proc/meminfo"))
            .and_then(|t| meminfo(&t, "SwapFree:"))
            .unwrap_or(0);
        let zram = read(Path::new("/proc/swaps")).is_some_and(|t| swaps_to_zram(&t));
        if free < SWAP_RESERVE || !zram {
            continue;
        }
        squeeze(&group, share, floor);
        if let Some(service) = &service {
            squeeze(service, share, SERVICE_FLOOR);
        }
        // Our own request can show up as waiting; count only what comes after.
        before = read(&group.join("memory.pressure")).and_then(|t| waited_micros(&t));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn share_grows_when_calm_and_shrinks_under_pressure() {
        assert!(next_share(0.01, 0.0, TARGET) > 0.01);
        assert!(next_share(0.01, 0.01, TARGET) < 0.005);
        assert!(next_share(0.01, 0.01, TARGET_UNSEEN) > 0.01);
        assert_eq!(next_share(MAX_SHARE, 0.0, TARGET), MAX_SHARE);
        assert_eq!(next_share(MIN_SHARE, 1.0, TARGET), MIN_SHARE);
    }

    #[test]
    fn only_the_browsers_own_group_is_used() {
        let own = "0::/user.slice/app.slice/app-astra-42.scope\n";
        assert_eq!(own_group(own, 42), Some("/sys/fs/cgroup/user.slice/app.slice/app-astra-42.scope".into()));
        assert_eq!(own_group(own, 2), None);
        assert_eq!(own_group("0::/user.slice/app.slice/vte-spawn-42.scope\n", 42), None);
        assert_eq!(own_group("0::/\n", 42), None);
        assert!(service_group("0::/user.slice/app.slice/app-astra\\x2dnotify@autostart.service\n").is_some());
        assert!(service_group("0::/user.slice/app.slice/app-gnome-astra\\x2dnotify-42.scope\n").is_some());
        assert!(service_group("0::/user.slice/app.slice/app-astra-42.scope\n").is_none());
    }

    #[test]
    fn reads_kernel_files() {
        let p = "some avg10=0.00 avg60=0.10 avg300=0.00 total=1234\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=9\n";
        assert_eq!(waited_micros(p), Some(1234));
        assert_eq!(waited_micros(""), None);
        assert_eq!(meminfo("MemTotal: 5 kB\nSwapFree:  2 kB\n", "SwapFree:"), Some(2048));
    }

    #[test]
    fn only_zram_with_the_highest_priority_counts() {
        let head = "Filename Type Size Used Priority\n";
        assert!(swaps_to_zram(&format!("{head}/dev/zram0 partition 9 1 100\n/swap.img file 9 1 -2\n")));
        assert!(!swaps_to_zram(&format!("{head}/dev/zram0 partition 9 1 5\n/swap.img file 9 1 10\n")));
        assert!(!swaps_to_zram(head));
    }
}
