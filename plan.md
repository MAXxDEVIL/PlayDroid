# Android games on Linux | Project plan

**Working name** PlayDroid · **Proposed command** `playdroid` · **First target** CachyOS / Arch Linux, x86_64, Wayland

## What a player should be able to do

Open the launcher, select a local Android game, see likely compatibility problems before installation, then press Play. The next time, launch from Favorites. If something fails, show which step failed and one useful next action.

**First proof of value** — Launch a legally obtained offline game from the terminal on the Ryzen 7 5700G / RX 6750 XT desktop. Complete a level or a full round using ordinary input, hear audio where available, close the game and reopen it. Record what actually worked. Prove this before spending time on library artwork or controller mapping.

## Technical approach

Use [Waydroid](https://docs.waydro.id/) to run Android in a Linux container. Let Waydroid own the Android image, app storage, graphics integration and Android windows. PlayDroid owns compatibility hints, user actions, library metadata, diagnostics and test records. This keeps the first release small enough for a solo developer. It also ties game support to the installed Android environment.

Start with an already initialized Waydroid installation. Link to [upstream setup](https://docs.waydro.id/usage/install-on-desktops) and the [Arch guide](https://wiki.archlinux.org/title/Waydroid). Keep privileged setup outside the launcher. Defer a VM backend until evidence shows a specific problem it can solve.

| Layer | Proposed implementation | Responsibility |
| --- | --- | --- |
| CLI | Python 3.11+, argparse | Scripts, human-readable errors and optional JSON |
| Desktop | PySide6 with Qt Widgets, optional dependency | Library, local APK picker, Play, status and retry |
| Core | Python dataclasses and small services | State transitions, validation and compatibility decisions |
| Runtime | Waydroid CLI via subprocess argument lists | Translate one version-sensitive interface into stable results |
| Storage | SQLite via sqlite3 | Favorites, last launch request and manual test notes |
| Tests | unittest, temporary directories and fake command runner | Run offline without Android, Qt or root |

Keep GUI imports out of the CLI. Run blocking operations in workers. Let the game open in its own Waydroid window. Only introduce a second runtime interface implementation when needed.

## First release contract

The following are proposed commands to build. Only the right column describes existing upstream operations.

| PlayDroid command | Expected behavior | Waydroid operation |
| --- | --- | --- |
| `playdroid doctor` | Check executable, architecture, Wayland environment, version and runtime state | `waydroid --version`, `waydroid status` |
| `playdroid list` | Show installed entries with labels and package IDs | `waydroid app list` |
| `playdroid play PACKAGE` | Validate against a fresh list and request launch once | `waydroid app launch PACKAGE` |
| `playdroid start` | Start a user session on explicit request and wait for readiness | `waydroid session start`, then status and list probes |
| `playdroid inspect FILE.apk` | Show native architectures and packaging warnings offline | None |
| `playdroid install FILE.apk` | Preview, confirm, install one local file and refresh the list | `waydroid app install ABSOLUTE_PATH` |
| `playdroid gui` | Open the desktop library | Same core as CLI |

**State handling.** Distinguish missing runtime, setup required, stopped, starting, ready and unknown. Keep container and session observations separate. A stopped session can omit container details. Missing fields alone cannot establish a stopped container. Treat an unsuccessful app-list probe as unavailable, never as an empty library. Unknown output should include a short sanitized diagnostic and a retry action.

**Process handling.** Use separate arguments, no shell, bounded output and per-command deadlines. Start with 5 seconds for probes, 15 for launch requests and 180 for installation. Tune from measurements. A session starter may stay in the foreground. For the first implementation let the CLI supervise it in a dedicated terminal, report readiness within 60 seconds and document its lifetime. Reuse existing sessions. Never stop a shared session on launcher exit. On install timeout, refresh state before any user-initiated retry.

**CLI results.** Support `--json` after each subcommand. Return a single object with schema_version, ok, code, data and message. Keep diagnostics off JSON stdout. Use exit 0 for success, 2 for invalid input, 3 for unavailable runtime, 4 for command failure and 5 for timeout. A successful launch returns `launch_requested`. Only a human playtest can mark a game playable.

## Compatibility decisions

Read ZIP entry names matching `lib/<abi>/*.so` without unpacking the archive. Check for AndroidManifest.xml. Bound archive size and directory complexity, reject unreadable or malformed files and avoid following links to special devices. Recheck the selected file before installation. This is a packaging check, never a safety guarantee.

| Observation | What the user sees |
| --- | --- |
| x86_64 libraries on the target x86_64 image | Candidate for testing. Android version, graphics or services may still prevent play. |
| ARM libraries only on the baseline x86_64 image | Unsupported on this baseline. Look for an official x86_64 or universal build. |
| Only 32-bit x86 libraries | Check guest 32-bit support. Host CPU alone cannot confirm it. |
| No standard native libraries or guest ABI unknown | Compatibility unknown. Explain what was detected. |
| Bundle, split set or extra game data required | Outside single-APK support. A standalone split may only be detected by the installer. |
| Login, integrity or anti-cheat refusal | Record the exact failure and direct users to supported platforms. |

Use confirmed guest ABIs when available. Label any assumption about the image. Do not bundle game APKs, proprietary translation libraries or Google services. No account spoofing, integrity workarounds or game modifications.

## Desktop experience and data

- **First run** shows the failed prerequisite with a specific fix and Recheck. When ready, show installed apps and let the user pin games. Do not guess that every app is a game.
- **Library** offers search, Favorites, Recent and Install APK. Display the package ID when labels collide. Disable repeated Play clicks while the request is pending.
- **Install** shows filename, size, detected ABIs and warnings. Require explicit confirmation. On success, compare package lists. If an update cannot be identified, say so. Never guess the package from the filename.
- **Data** lives in `$XDG_DATA_HOME/playdroid/library.sqlite3` with fallback to `~/.local/share/playdroid/`. Key entries by package ID for the single supported Android user. Store label, favorite, last_requested_at and optional test note. Preserve favorites across temporary outages. Keep saves inside Android.
- **Privacy** defaults to local-only operation. Redact home paths, network addresses and identifiers from shared diagnostics. Let the player preview exports. Never upload logs automatically.

## Gaming tests and limits

Test the AMD desktop first. Record both host GPUs and the renderer observed inside Android when available. A detected RX 6750 XT alone does not establish which GPU renders the game. Treat the RTX 5060 laptop on Omarchy as a separate experimental target. Record software rendering explicitly. Avoid automatic driver, kernel or GPU changes.

Start with a simple offline tap game and a native x86_64 game with keyboard or controller support. Test movement, audio, focus changes, resizing and relaunch. Defer touch mapping until a focused-window method works reliably on Wayland. Reject global key capture. Keep native controls available if mapping is infeasible.

For each test record game/version, source, architecture, Android image, Waydroid version, compositor, renderer, input, audio, minutes played, outcome and reproduction steps. Distinguish **untested**, **install failed**, **launch failed**, **opens**, **playable** and **blocked**. Measure request time separately from time to first playable frame. Publish no FPS figures without a reproducible measurement method.

## Engineering references

- [Waydroid commands](https://docs.waydro.id/usage/waydroid-command-line-options) and [app management](https://docs.waydro.id/usage/install-and-run-android-applications) define the integration surface. Check installed help and capture sanitized output before relying on its format.
- [Android native ABI guide](https://developer.android.com/ndk/guides/abis) explains library locations and the distinction between device and package architectures.
- Follow [roadmap.md](roadmap.md) for implementation order and [prompt.md](prompt.md) for the agent handoff.
