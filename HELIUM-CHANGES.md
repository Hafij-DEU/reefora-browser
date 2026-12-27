# What Reefora changes in Helium

Read this at every Helium update. Helium's own files are never edited by hand:
`scripts/build.py` applies everything below to a fresh release. Add a line here
when a new change is made.

Current base: see `packaging/HELIUM_VERSION`.

## In the engine (check first, most likely to break)

| Change | Where | How it is found | Check | If it breaks |
| --- | --- | --- | --- | --- |
| Outline of container tabs, 2.5 instead of 1 px | `thicker_outline` | One unique run of bytes in `ContainerTabAccent::Paint` | A container tab has a thick outline | Compare `container_tab_accent.cc` in Helium's source, find the stroke width again |
| 32 px of space left of the tabs | `space_before_tabs` | End of `BrowserFrameViewLinux::GetBrowserLayoutParams` | `tests/chromium/n7.py`; right-click and drag there | Find the function in the table of `BrowserFrameViewLinux` (entry 141 in Chromium 159). It returns a rectangle, then width and height taken at the left and at the right |

The build stops when the bytes are not found exactly once. Either one can be left
out for a release: remove its call in `scripts/build.py`. A security update should
not wait for them.

## In Helium's pages and resources (`.pak` files)

| Change | Check |
| --- | --- |
| Name and icons | Settings > About, password manager, extensions page, dock (`k1.py`) |
| `chrome://settings` answers questions about containers (`CONTAINERS_JS`) | `n1.py`, `n6.py`. Uses `ContainersSettingsHandler`: `getNewTabTarget`, `getContainers`, `setNewTabTarget` |
| Shields panel and icons in uBlock Origin (`shields/`) | The shield opens and blocks on a news site |

## What Reefora expects of the engine without changing it

| Expectation | Used by | Check |
| --- | --- | --- |
| Settings `helium.containers.enabled`, `.new_tab_target`, `.used` | `notify-helper`, start script | `n1.py` |
| Only blank new tabs get the container for new tabs | `extension/containers.js` | `n1.py` |
| Each container has its own `localStorage`, also for extensions | `extension/spaces.js` (passwords) | `n6.py` |
| Folder of a container: first 12 hex digits of SHA-256 of its ID | `delete_private` in `notify-helper` | `n3.py` |
| No AV1 on the graphics chip, so YouTube gets VP9 | `extension/video-codec.js` | `d1.py`. Remove the script when AV1 shows `VaapiVideoDecoder` |
| More permissions in `extension/manifest.json` turn the extension off | all of it | `k1.py` |

## At every Helium update

1. Read the release notes of Helium for containers, tabs and settings.
2. Build. Repair or leave out what the build reports.
3. Run `k1.py` alone (update from the installed version), then `n1`, `n2`, `n3`,
   `n5`, `n6`, `n7`, `l1`, `v1`, `v3` in `tests/chromium/`.
4. Go through the "Check" columns above.
5. Before installing: a copy of `~/.config/astra-browser`. An older engine may not
   be able to read a profile that a newer one has used.
6. Write the new version and what had to be repaired below.

## Log

| Date | Helium | Reefora | Repaired |
| --- | --- | --- | --- |
| 2026-12-27 | 0.23.4.1 (Chromium 159) | 2.8.2 | First record |
