# PlayDroid
PlayDroid is an experimental Android game launcher for CachyOS and Arch Linux on x86_64 Wayland desktops.

## Quick start

The CLI checks the host, starts a session on request, inspects and installs
standalone APKs, lists Android apps and requests launches. The optional desktop
library adds search, favorites and recent requests. Custom controls are future work.
Use Python 3.11+ on CachyOS/Arch x86_64. Runtime commands require a
[configured Waydroid installation](https://docs.waydro.id/usage/install-on-desktops)
on Wayland. PlayDroid does not configure the host.

From the repository root, create a virtual environment and activate it.

**Bash**

```bash
python -m venv .venv
source .venv/bin/activate
```

**Fish**

```fish
python -m venv .venv
source .venv/bin/activate.fish
```

**Either shell**

```sh
python -m pip install -e .
python -m unittest discover -v
playdroid doctor --json
python -m playdroid list
```

Installation may fetch build tools. For offline tests without installation,
run `env PYTHONPATH=src python -m unittest discover -v` in either shell.
Tests use synthetic Waydroid output and never launch Android apps.

### Optional desktop (Bash or Fish)

With the environment activated, install Qt support and open the library:

```sh
python -m pip install -e '.[gui]'
playdroid gui
```

Use **Recheck** after starting Waydroid. Search by name or package ID, select a
row and choose **Add favorite** or **Play**. **Recent** tracks successful desktop
launch requests. **Install APK** previews the file and asks for confirmation.
Cancelling stops the local request; Android may already have acted on it.
Recheck before retrying. Closing the library does not stop Waydroid.

Metadata lives in `$XDG_DATA_HOME/playdroid/library.sqlite3`, defaulting to
`~/.local/share/playdroid/library.sqlite3`. Cached apps remain visible during
outages. Game saves stay in Android.

Select an app and choose **Test note…** to record manual observations, even
while offline. For native controllers, include the model, connection type,
movement and buttons before and after reconnecting. Each package has one
local note. Clear the text and accept to remove it. PlayDroid never infers
controller support from a launch.

`python -m unittest discover -v` includes offscreen desktop tests when Qt is
installed. Run `env QT_SCALE_FACTOR=1.5 python -m unittest tests.test_gui`
to repeat them at 150% scaling.

To launch an authorized game, replace `PACKAGE` in `playdroid play PACKAGE`
with its exact installed ID. `launch_requested` does not verify gameplay.
Waydroid may start a session itself if it stops between validation and launch.

For a warm launch, `playdroid play PACKAGE --json` reports `data.request_ms`
for the Waydroid launch command alone. It excludes the status and app-list
checks. Time the first playable frame separately by observation. Record
three trials under matching conditions in the [test log](roadmap.md#evidence-template).

Append `--json` to any command for one object containing `schema_version`,
`ok`, `code`, `data` and `message`. Exit codes: 0 success, 2 invalid input,
3 unavailable runtime or host, 4 command or output failure, 5 timeout.
Probes have a 5-second deadline; launch requests have 15 seconds.

### Session and APK workflow (Bash or Fish)

Run `playdroid start` in a dedicated terminal. It reuses an existing session
and waits up to 60 seconds for status and app listing to succeed. If Waydroid
keeps its starter in the foreground, PlayDroid prints readiness, flushes JSON
if requested, then waits. Keep that terminal open. Interrupting it may end
the new session. PlayDroid never issues a session stop command. If setup is
incomplete, follow the linked Waydroid guide, then rerun `playdroid doctor`.

In a second terminal, activate the same environment. Replace the example path
with a trusted APK you are authorized to install:

```sh
playdroid inspect "/path/to/game file.apk"
playdroid install "/path/to/game file.apk"
playdroid list
```

Inspection runs offline without extracting files. It checks ZIP metadata and
manifest presence, assumes an x86_64 guest, and cannot verify safety, signing,
split dependencies or playability. Limits: 2 GiB archive, 32,768 entries,
4 MiB central directory. ZIP64, symlinks and bundles are unsupported.

Review the preview before answering `yes`. ABI warnings are advisory. JSON
and non-interactive installs cancel unless explicitly approved with `--yes`.
The installer gets one request with a 180-second deadline. A list comparison
shows newly visible packages; updates may remain unidentified. After a timeout
PlayDroid tries to refresh the list. Check Android before manually retrying.

## Local builds

To build a wheel in the activated environment, run
`python -m pip wheel --no-deps --wheel-dir dist .`. The wheel provides the
CLI and optional GUI code. Desktop menu integration is packaged separately.

For Arch, start in the checkout root outside the virtual environment. The
local recipe needs `base-devel`, `python`, `python-build`, `python-installer`,
`python-setuptools`, `python-wheel` and `desktop-file-utils`.

```sh
cd packaging/arch
makepkg --cleanbuild
```

This builds two local packages without installing them. `playdroid` contains
the CLI and Python modules. `playdroid-desktop` adds the launcher entry and
icon and requires the matching core build and `pyside6` 6.6+. Waydroid is an
external runtime; offline inspection works without it. Rebuild the packages
after an Arch Python minor-version upgrade.

**Distribution pending:** This checkout has no project license. The icon is
original SVG artwork. No game assets, APKs, Android images or Qt binaries
are bundled. Choose a license covering code and artwork before redistribution.

## Compatibility and limits

No game has a verified playtest yet. These are packaging hints for an assumed
x86_64 guest. The host CPU and GPU do not establish the guest ABI or renderer.

| APK contents | Expected result |
| --- | --- |
| x86_64, including mixed builds | Candidate for testing |
| 32-bit x86 only | Requires 32-bit guest support |
| ARM only | Unsupported on the baseline image |
| No recognized native libraries | Unknown; test on the target image |
| Split sets, bundles or extra game data | Outside the single-APK workflow |

Games may depend on unavailable services, graphics features or touch input.
For integrity or anti-cheat refusals, use a supported platform.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| Missing Waydroid or incomplete setup | Check `waydroid --version` and follow the [Arch guide](https://wiki.archlinux.org/title/Waydroid). |
| Stopped session | Run `playdroid start` in a dedicated terminal and select **Recheck**. |
| Unknown state or cached apps | Compare `waydroid status` and `waydroid app list`. Redact identifiers before sharing output. |
| Missing GUI | Install the GUI extra in the active environment or use the matching Arch desktop package. |
| Install timed out or package unclear | Check the Android app list before retrying. Updates may leave package IDs unchanged. |
| Game never opens | Compare a direct Waydroid launch of the same authorized game. Record the error and guest renderer. |
