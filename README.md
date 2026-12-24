# PlayDroid
A lightweight, open-source Android game launcher for Linux powered by Waydroid, featuring APK management, compatibility detection, a modern game library, and customizable gaming controls.

## Current scope: experimental CLI and desktop library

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

`python -m unittest discover -v` includes offscreen desktop tests when Qt is
installed. Run `env QT_SCALE_FACTOR=1.5 python -m unittest tests.test_gui`
to repeat them at 150% scaling.

To launch an authorized game, replace `PACKAGE` in `playdroid play PACKAGE`
with its exact installed ID. `launch_requested` does not verify gameplay.
Waydroid may start a session itself if it stops between validation and launch.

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
