# PlayDroid | Development roadmap

Use [plan.md](plan.md) as the technical contract. Estimates assume one part-time developer, access to a Wayland desktop and a working Waydroid installation. Allow roughly 4–7 weeks for the desktop MVP. Host setup and game-specific debugging can extend that estimate.

## M0 · Establish a baseline · 1–2 days

- [ ] On CachyOS, record CPU, GPUs, compositor, kernel, Android image and Waydroid version. Keep account identifiers out of fixtures.
- [ ] Choose an offline game from a trusted source that permits local installation. Prefer a single APK with x86_64 support or no native code. Record its source and version.
- [ ] Check the runtime directly with the commands below. Use the actual package ID returned by the list. Install only if the selected game is absent and installation is authorized.

```sh
waydroid --version
waydroid status
waydroid app list
# Optional, replacing the path with the selected APK
waydroid app install "/absolute/path/to/game.apk"
waydroid app list
waydroid app launch com.example.game
```

- [ ] Capture sanitized ready and stopped output when available. Do not interrupt an active session to obtain a fixture.
- [ ] Play one round and relaunch. If it fails directly, investigate the runtime or switch test games before attributing the failure to launcher code.

**Exit check** — Record one successful manual run. Without a suitable host, start M1 using explicitly synthetic fixtures and keep this check open.

Read-only baseline: `/etc/os-release`, `uname -rm`, `/proc/cpuinfo`, `lspci`
and desktop checks showed CachyOS x86_64, kernel `7.3.9-1-cachyos-eac`,
Ryzen 7 5700G, AMD Navi 22 and Cezanne, KDE/KWin with a Wayland socket.
`waydroid --version` returned 127 (command missing). Android image, renderer,
real output samples and authorized gameplay remain pending.

## M1 · Launch an installed game · 3–5 days

- [x] Create the Python package, console entry point, injectable process runner and CLI tests.
- [x] Implement `doctor`, `list` and `play PACKAGE` with text and JSON output. Keep these commands independent of Qt.
- [x] Exercise missing binary, stopped session, ambiguous status, duplicate labels, valid empty list, malformed output, invalid ID, nonzero exit and timeout.
- [ ] Compare direct launch and CLI launch for the same installed game. Test repeated requests and a package removed between listing and launching.

**Exit check** — Offline tests pass. A real game starts from the CLI and accepts input. Record both results separately. A mocked launch cannot close the hardware check.

Offline: `python -m unittest discover -v` passed with synthetic fixtures.
`playdroid doctor --json` and `python -m playdroid list --json` both reported
`missing_runtime` (exit 3). Real launch comparison and input remain pending.

## M2 · Session and APK workflow · 5–8 days

- [x] Add explicit `start` with a readiness deadline and documented foreground behavior. Reuse an existing session. Explain how to recover when host setup is incomplete.
- [x] Implement `inspect` using generated ZIP fixtures for ARM-only, x86_64, mixed, no native libraries, missing manifest, corrupt and oversized input.
- [x] Implement confirmed single-file `install`. Handle paths with spaces, cancellation, installer rejection, ambiguous updates and timeouts without automatic retries.
- [ ] Run the complete inspect → install → list → play flow on a trusted game. Verify that cancelling causes no install command.

**Exit check** — A fresh local APK can reach gameplay. An ARM-only fixture gives a clear baseline warning before installation. Closing the launcher leaves an existing session available.

Offline: `env PYTHONPATH=src python -m unittest discover` passed 25 tests.
Synthetic fixtures verified the ARM warning, session reuse, cancellation without
an install command and one refresh after timeout. Real session lifetime,
installation and gameplay remain unverified.

## M3 · Desktop MVP · 1–2 weeks

- [x] Build the optional PySide6 desktop shell around the existing services. Add setup guidance, search, favorites, recent launches, APK picker, confirmation and retry.
- [x] Persist library metadata with a schema version and transactional SQLite changes. Test restart, duplicate app names and temporary runtime loss.
- [x] Test keyboard navigation, clear focus, 1280×720 and 1920×1080 layouts, display scaling and cancellation during slow commands.
- [ ] Test two games for ten minutes each. Include one native x86_64 title if available. Record input, audio and relaunch separately.

**Exit check** — A player can install, pin, launch and reopen a game from the GUI. The interface remains responsive during a simulated slow install. CLI functionality survives removal of the GUI dependency.

Offline: `python -m unittest discover` passed with Qt and with Qt absent
(desktop tests skipped). `env QT_SCALE_FACTOR=1.5 python -m unittest tests.test_gui`
passed. Offscreen tests used synthetic apps at both target window sizes,
checked keyboard focus and filtered the library during a slow mock install
before cancellation. Physical Wayland testing and both playtests remain open.

## M4 · Arch release candidate · 4–7 days

- [x] Build a wheel and an Arch PKGBUILD. Document Python, optional Qt and external Waydroid requirements. Add a desktop entry and original icon.
- [x] Run offline tests in hosted CI.
- [x] Test package install, upgrade and removal on a clean Arch-based system. Check that removal leaves synthetic data in Waydroid directories untouched.
- [ ] Repeat three warm launches per test game. Record median and range for request time and manually observed time to playable state. Compare against the M0 baseline under the same conditions.
- [x] Write a quick start, known limitations, troubleshooting guide and compatibility table.
- [ ] Choose a project license and confirm distribution rights for the code and icon before publishing.

Local evidence: `python -m build --wheel --no-isolation` produced the development
wheel. `desktop-file-validate` and `actionlint` passed. In a disposable rootless
Arch Linux base container, `makepkg` passed 34 tests per build. `pacman -U`
installed both packages, then upgraded revision 1 to a test-only revision 2.
`pacman -R` removed both packages and the CLI. Synthetic files survived under
`/var/lib/waydroid` and the test user's `~/.local/share/waydroid`. No actual
Android installation or game saves were used.

[Hosted run 1](https://github.com/MAXxDEVIL/PlayDroid/actions/runs/51638679580)
passed the Python 3.11 CLI checks, failed during desktop dependency setup
and cancelled 3.14. The revised workflow passed `actionlint`. Its shell steps
passed locally in clean Python 3.11 and 3.14 Debian containers: 29 passed
and 5 skipped without Qt, then 34 passed with Qt on each version.
[Hosted run 2](https://github.com/MAXxDEVIL/PlayDroid/actions/runs/51639337165)
passed CLI and offscreen desktop checks on Python 3.11 and 3.14 at `d0da7bf`.
Synthetic timing tests confirm `request_ms`
excludes preflight checks. No real launch times have been measured.

**v0.1 release gate** — M0–M4 evidence exists, two games meet the ten-minute test on the AMD host, no outstanding data-loss or unintended system-change bugs remain, and a clean install succeeds. Keep the build labeled experimental until then.

## M5 · After v0.1 · Prioritize from test evidence

| Priority | Experiment | Decision rule |
| --- | --- | --- |
| 1 | Native controller input and reconnect | Document which games work without remapping. |
| 2 | Per-game touch mapping | Prototype one tap and one hold. Require correct scaling, release on lost focus and no input outside the game. Drop the feature if those conditions fail. |
| 3 | NVIDIA laptop and additional compositors | Repeat the same two games. Publish results by machine and renderer. |
| 4 | ARM-only titles and split packages | Investigate supported, redistributable options separately. Keep unsupported labels until verified. |
| 5 | Additional Linux packages or runtime | Expand only when real test failures justify the maintenance cost. |

## Evidence template

Copy one row per game and environment into the project test log. All milestones begin unverified.

| Date / build | Game / version / source | Host / compositor / renderer | Android / Waydroid / ABI | Input / audio | Minutes / relaunch | Outcome / issue |
| --- | --- | --- | --- | --- | --- | --- |
| Pending | — | — | — | — | — | Untested |

For each game, record the reproduction steps and three warm trials. Keep the
same session, renderer and initial game state for direct and launcher runs.
Record request duration and time to first playable frame separately, with
median and min–max for each. For native controller testing, note the model,
connection type, movement and button response before disconnecting, after
reconnecting and after relaunch. Record any stuck input or required restart.

For each work session, check only completed items, record commands and observed results, and leave the next unresolved item visible.
