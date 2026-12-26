"""Synthetic Waydroid fixtures only. No Android or game access."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, call, patch

from playdroid.cli import main
from playdroid.runner import MAX_OUTPUT, OutputLimitExceeded, run

READY = "Session:\tRUNNING\nContainer:\tRUNNING\nSession user:\tprivate(1000)\n"
APPS = """Name: Example
packageName: com.example.one
categories:
\tandroid.intent.category.LAUNCHER
Name: Example
packageName: com.example.two
categories:
"""
STATUS = call(["waydroid", "status"], 5)
LIST = call(["waydroid", "app", "list"], 5)
LAUNCH = call(["waydroid", "app", "launch", "com.example.two"], 15)


def result(stdout="", stderr="", status=0):
    return subprocess.CompletedProcess([], status, stdout, stderr)


class CliTests(unittest.TestCase):
    def check(self, args, replies, calls, status, code):
        runner = Mock(side_effect=replies)
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            actual = main([*args, "--json"], runner)
        self.assertEqual(runner.call_args_list, calls)
        self.assertEqual(actual, status)
        self.assertEqual(err.getvalue(), "")
        response = json.loads(out.getvalue())
        self.assertEqual(set(response), {"schema_version", "ok", "code", "data", "message"})
        self.assertEqual(response["schema_version"], 1)
        self.assertEqual(response["ok"], status == 0)
        self.assertEqual(response["code"], code)
        self.assertNotIn("private", out.getvalue())
        return response["data"]

    @patch("platform.machine", return_value="x86_64")
    @patch.dict(os.environ, WAYLAND_DISPLAY="wayland-0")
    def test_doctor(self, machine):
        for arch, display, status, code in (
            ("x86_64", "wayland-0", 0, "ready"),
            ("aarch64", "wayland-0", 3, "unsupported_host"),
            ("x86_64", "", 3, "unsupported_host"),
        ):
            machine.return_value = arch
            os.environ["WAYLAND_DISPLAY"] = display
            data = self.check(["doctor"], [result("1.5.0\n"), result(READY)],
                              [call(["waydroid", "--version"], 5), STATUS], status, code)
            self.assertEqual(data["version"], "1.5.0")
            self.assertEqual(data["wayland"], bool(display))
            self.assertEqual(data["architecture"], arch)

    def test_missing(self):
        self.check(["doctor"], [FileNotFoundError()], [call(["waydroid", "--version"], 5)],
                   3, "missing_runtime")

    def test_unavailable(self):
        for text, code in (
            ("Session: STOPPED\nVendor type: MAINLINE", "stopped"),
            ("Session: RUNNING\nContainer: STARTING", "starting"),
            ("Session: RUNNING", "unknown"),
            (READY + "Session: STOPPED", "unknown"),
            (READY + "unexpected error", "unknown"),
            ("Session: private", "unknown"),
            ("Waydroid is not initialized", "setup_required"),
        ):
            with self.subTest(text=text):
                data = self.check(["play", "com.example.two"], [result(text)], [STATUS], 3, code)
                if code == "stopped":
                    self.assertIsNone(data["container"])

    def test_idle_container_allows_app_commands(self):
        idle = result("Session: RUNNING\nContainer: FROZEN")
        data = self.check(["list"], [idle, result(APPS)], [STATUS, LIST], 0, "listed")
        self.assertEqual(data["container"], "FROZEN")
        self.assertEqual(data["state"], "ready")

    def test_duplicate_labels_and_empty_list(self):
        for text, expected in ((APPS, ["com.example.one", "com.example.two"]), ("", [])):
            data = self.check(["list"], [result(READY), result(text)], [STATUS, LIST], 0, "listed")
            self.assertEqual(data["apps"], [{"label": "Example", "package": p} for p in expected])

    def test_exact_launch(self):
        events = []

        def respond(argv, timeout):
            events.append(argv[-1])
            return result({"status": READY, "list": APPS}.get(argv[-1], ""))

        def clock():
            events.append("clock")
            return len(events) * 1_250_000

        with patch("playdroid.runtime.time.monotonic_ns", clock):
            data = self.check(["play", "com.example.two"], respond,
                              [STATUS, LIST, LAUNCH], 0, "launch_requested")
        self.assertEqual(events, ["status", "list", "clock", "com.example.two", "clock"])
        self.assertEqual(data["request_ms"], 2.5)

    def test_fresh_list_on_each_request(self):
        runner = Mock(side_effect=[result(READY), result(APPS), result(), result(READY), result()])
        with redirect_stdout(io.StringIO()):
            args = ["play", "com.example.two", "--json"]
            self.assertEqual(main(args, runner), 0)
            self.assertEqual(main(args, runner), 2)
        self.assertEqual(runner.call_args_list, [STATUS, LIST, LAUNCH, STATUS, LIST])

    def test_rejected_input(self):
        self.check(["play"], [], [], 2, "invalid_input")
        for package in ("Example", "com..two", "com.example;bad", "com.example.two\n"):
            self.check(["play", package], [], [], 2, "invalid_package")
        for package in ("com.example.tw", "com.example.Two"):
            self.check(["play", package], [result(READY), result(APPS)],
                       [STATUS, LIST], 2, "not_installed")

    def test_malformed_list_never_launches(self):
        for text in ("garbage", "packageName: com.x", "Name: Missing", APPS + APPS,
                     APPS + "Name: incomplete", "Name: X\npackageName: bad id"):
            self.check(["play", "com.example.two"], [result(READY), result(text)],
                       [STATUS, LIST], 4, "invalid_list")

    def test_failed_probe_is_not_empty(self):
        for failure, status, code in (
            (result(stderr="private", status=1), 4, "command_failed"),
            (result(stderr="WayDroid session is stopped"), 3, "stopped"),
            (result(stderr="Failed to access IPlatform service"), 4, "command_failed"),
            (subprocess.TimeoutExpired([], 5), 5, "timeout"),
            (OutputLimitExceeded(), 4, "output_limit"),
        ):
            data = self.check(["list"], [result(READY), failure], [STATUS, LIST], status, code)
            self.assertNotIn("apps", data)

    def test_launch_failure_never_retries(self):
        for failure, status, code in (
            (result(status=1), 4, "command_failed"),
            (result("unexpected"), 4, "unknown_launch"),
            (subprocess.TimeoutExpired([], 15), 5, "timeout"),
        ):
            self.check(["play", "com.example.two"], [result(READY), result(APPS), failure],
                       [STATUS, LIST, LAUNCH], status, code)

    def test_text(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["list"], Mock(side_effect=[result(READY), result(APPS)])), 0)
        self.assertIn("Example\tcom.example.two", out.getvalue())


class RunnerTests(unittest.TestCase):
    def test_streams(self):
        proc = run([sys.executable, "-c", "import sys; print('a'); print('b', file=sys.stderr)"], 5)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "a\n", "b\n"))

    def test_output_limit(self):
        with self.assertRaises(OutputLimitExceeded):
            run([sys.executable, "-c", f"print('x' * {MAX_OUTPUT})"], 5)

    def test_deadline(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            run([sys.executable, "-c", "import time; time.sleep(10)"], 0.05)

    def test_cancel_silent_process(self):
        with self.assertRaises(InterruptedError):
            run([sys.executable, "-c", "import time; time.sleep(10)"], 2,
                cancelled=Mock(side_effect=[False, True]))
