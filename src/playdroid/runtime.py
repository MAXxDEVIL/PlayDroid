"""Waydroid command contract and output parsers."""

import os
import platform
import re
import subprocess
import time

from .runner import OutputLimitExceeded, run

PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+")


class Failure(Exception):
    def __init__(self, exit_code, code, message):
        super().__init__(message)
        self.exit_code = exit_code
        self.code = code


def parse_status(text):
    fields = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        if not sep or not key.strip():
            return "unknown", None, None
        key = key.strip()
        if key in ("Session", "Container"):
            if key in fields:
                return "unknown", None, None
            fields[key] = value.strip()
    session = fields.get("Session")
    container = fields.get("Container")
    if session not in ("RUNNING", "STOPPED", "STARTING"):
        session = None
    if container not in ("RUNNING", "STOPPED", "STARTING", "FROZEN"):
        container = None
    state = "unknown"
    if session == "STOPPED":
        state = "stopped"
    elif session == "STARTING" or (session == "RUNNING" and container == "STARTING"):
        state = "starting"
    elif session == "RUNNING" and container in ("RUNNING", "FROZEN"):
        # Waydroid wakes an idle container for app commands.
        state = "ready"
    return state, session, container


def parse_apps(text):
    invalid = Failure(4, "invalid_list", "Unrecognized app list. Check waydroid app list and retry.")
    apps = []
    seen = set()
    label = None
    categories = False
    for line in text.splitlines():
        if not line.strip():
            continue
        if categories and line.startswith("\t"):
            continue
        key, sep, value = line.partition(":")
        value = value.strip()
        if not sep:
            raise invalid
        if key == "Name" and label is None and value and value.isprintable():
            label = value
            categories = False
        elif key == "packageName" and label and PACKAGE.fullmatch(value) and value not in seen:
            apps.append({"label": label, "package": value})
            seen.add(value)
            label = None
        elif key == "categories" and not value and apps and label is None and not categories:
            categories = True
        else:
            raise invalid
    if label is not None:
        raise invalid
    return apps


def command(runner, *args, timeout=5):
    step = " ".join(args[:2])
    try:
        result = runner(["waydroid", *args], timeout)
    except FileNotFoundError:
        raise Failure(3, "missing_runtime", "Waydroid missing. Check installation and PATH.")
    except InterruptedError:
        raise Failure(2, "cancelled", "Request cancelled. Recheck Android before retrying.")
    except subprocess.TimeoutExpired:
        raise Failure(5, "timeout", f"{step} timed out after {timeout}s. Check waydroid status.")
    except OutputLimitExceeded:
        raise Failure(4, "output_limit", f"{step} exceeded the 1 MiB output limit.")
    except (OSError, UnicodeError):
        raise Failure(4, "command_failed", f"Cannot run or decode {step}. Check Waydroid.")
    # App labels are user-controlled and may contain diagnostic phrases.
    output = result.stderr.lower()
    if not result.stdout.lstrip().startswith("Name:"):
        output += "\n" + result.stdout.lower()
    if "waydroid is not initialized" in output:
        raise Failure(3, "setup_required", "Complete Waydroid setup and retry.")
    if "waydroid session is stopped" in output:
        raise Failure(3, "stopped", "Start your Waydroid session and retry.")
    if result.returncode or result.stderr.strip():
        raise Failure(4, "command_failed", f"{step} failed or emitted diagnostics. Check Waydroid logs.")
    return result.stdout


def spawn_session(argv):
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def start(data, runner, spawn):
    deadline = time.monotonic() + 60
    child = None
    first = True

    def probe(*args):
        left = deadline - time.monotonic()
        if left <= 0:
            raise Failure(5, "timeout", "Session not ready within 60s. Check waydroid status.")
        return command(runner, *args, timeout=min(5, left))

    try:
        while True:
            state, session, container = parse_status(probe("status"))
            data.update(state=state, session=session, container=container)
            if state == "unknown":
                raise Failure(3, state, "Unclear session state. Check waydroid status before starting.")
            if first and state == "stopped":
                try:
                    child = spawn(["waydroid", "session", "start"])
                except OSError:
                    raise Failure(4, "start_failed", "Cannot start Waydroid. Check host setup.")
            if state == "ready":
                try:
                    parse_apps(probe("app", "list"))
                except Failure as exc:
                    # Android can report RUNNING before the app service responds.
                    if exc.code not in ("command_failed", "stopped", "timeout"):
                        raise
                else:
                    data["started"] = child is not None
                    return child
            if child is not None and child.poll() not in (None, 0):
                raise Failure(4, "start_failed", "Session starter failed. Check Waydroid setup and logs.")
            first = False
            time.sleep(max(0, min(1, deadline - time.monotonic())))
    except BaseException:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        raise


def execute(action, package, data, runner=run):
    if action == "play" and not PACKAGE.fullmatch(package):
        raise Failure(2, "invalid_package", "Provide an exact package ID from playdroid list.")
    if action == "doctor":
        data.update(architecture=platform.machine(), wayland=bool(os.getenv("WAYLAND_DISPLAY")))
        version = command(runner, "--version").strip()
        if not re.fullmatch(r"(?:Waydroid\s+)?v?\d+(?:\.\d+)+(?:[-+~][\w.-]+)?", version, re.I):
            raise Failure(4, "invalid_version", "Unrecognized version. Check waydroid --version.")
        data["version"] = version

    state, session, container = parse_status(command(runner, "status"))
    data.update(state=state, session=session, container=container)
    if state != "ready":
        raise Failure(3, state, f"Waydroid state: {state}. Check waydroid status and retry.")
    if action == "doctor":
        if data["architecture"] != "x86_64" or not data["wayland"]:
            raise Failure(3, "unsupported_host", "Use an x86_64 desktop with WAYLAND_DISPLAY set.")
        return "ready", "Waydroid is running."

    apps = parse_apps(command(runner, "app", "list"))
    if action == "list":
        data["apps"] = apps
        return "listed", f"{len(apps)} installed apps."
    if not any(app["package"] == package for app in apps):
        raise Failure(2, "not_installed", "Package absent. Check playdroid list.")
    started = time.monotonic_ns()
    output = command(runner, "app", "launch", package, timeout=15)
    elapsed = time.monotonic_ns() - started
    if output.strip():
        raise Failure(4, "unknown_launch", "Unexpected launch output. Check Android before retrying.")
    data.update(package=package, request_ms=elapsed / 1_000_000)
    return "launch_requested", f"Launch requested for {package}. Gameplay unverified."
