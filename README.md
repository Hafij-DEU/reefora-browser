# Reefora Browser

A desktop web browser for Linux that is fast and uses less memory. It is made
out of a [Helium](https://github.com/imputnet/helium-linux) release, which is
based on Chromium and includes uBlock Origin.

| Folder | What it is |
| --- | --- |
| `extension/` | The built-in Reefora extension: dark pages, video resume, Alt+P, website apps and notifications, What's new. `changelog.json` is the only place where releases are described. |
| `extension-start/` | The page of a new tab, an extension of its own. Its pictures are drawn by `scripts/backgrounds.py`. Raise its version after a change. |
| `ring/` | Goes into the small WhatsApp without a window that rings while Reefora is closed (`notify-helper/src/ring.rs`). |
| `shields/` | The Shields panel and icons, put into the included uBlock Origin. |
| `memory-helper/` | `astra-memory`: keeps memory the browser does not use in zram. |
| `notify-helper/` | `astra-notify`: website notifications while the browser is closed, and launcher entries for website apps. |
| `packaging/`, `scripts/` | The start script and what makes the `.deb`. |
| `HELIUM-CHANGES.md` | Everything that is changed in Helium, and what to check when it is updated. |

## Install

Ubuntu or Debian, 64-bit (x86_64). Download the `.deb` of the
[latest release](https://github.com/Hafij-DEU/reefora-browser/releases/latest), then:

```bash
sudo apt install ./reefora-browser_*_amd64.deb
```

Reefora does not update its engine by itself. Install new releases, they bring the
security fixes of Chromium.

## Make a release

1. Add the version to the top of `extension/changelog.json`, and to
   `extension/manifest.json`.
2. For a newer Helium: download the `x86_64_linux.tar.xz` of its release, check
   its SHA-256, unpack it, and write its version into `packaging/HELIUM_VERSION`.
3. `packaging/build-deb.sh HELIUM_DIR` writes the package to `dist/`.

`packaging/extension-key.pem` and `start-key.pem` sign the extensions and decide
their IDs. Keep them: with other keys, settings such as dark sites are lost at the
next update. They are not part of the package or of this repository. Do not add permissions to
`extension/manifest.json`: Chromium turns an extension off when it wants more.

Website notifications go through the push service of Mozilla, like those of
Firefox. The content is encrypted between the website and this computer.

Security fixes come with new Helium releases, so make a new package for each.

## License

GPL-3.0, see `LICENSE`. Reefora is built on [Helium](https://github.com/imputnet/helium)
(GPL-3.0), [Chromium](https://www.chromium.org/) and
[uBlock Origin](https://github.com/gorhill/uBlock) (GPL-3.0), and is not made by or
affiliated with their makers. The changes to them are in `scripts/build.py` and
`shields/`; their source is at the links, in the version of `packaging/HELIUM_VERSION`.
