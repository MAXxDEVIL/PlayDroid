"""Synthetic ZIPs and session processes; no real installation or startup."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch
from zipfile import ZipFile

from playdroid import apk
from playdroid.cli import main
from tests.test_cli import APPS, LIST, READY, STATUS, result


class Workflow(unittest.TestCase):
    def invoke(self, args, replies, calls, status, code, spawn=None):
        runner = Mock(side_effect=replies)
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            actual = main([*args, "--json"], runner, spawn)
        self.assertEqual(runner.call_args_list, calls)
        response = json.loads(out.getvalue())
        self.assertEqual((actual, response["code"]), (status, code), response)
        return response["data"]

    def test_existing_session(self):
        spawn = Mock()
        data = self.invoke(["start"], [result(READY), result()], [STATUS, LIST], 0, "ready", spawn)
        self.assertFalse(data["started"])
        spawn.assert_not_called()

    @patch("playdroid.runtime.time.sleep", return_value=None)
    def test_supervise(self, sleep):
        spawn = Mock()
        spawn.return_value.poll.return_value = None
        replies = [result("Session: STOPPED"), result(READY), subprocess.TimeoutExpired([], 5),
                   result(READY), result(stderr="not ready"),
                   result(READY), result(APPS)]
        self.invoke(["start"], replies, [STATUS] + [STATUS, LIST] * 3, 0, "ready", spawn)
        spawn.assert_called_once_with(["waydroid", "session", "start"])
        spawn.return_value.wait.assert_called_once_with()
        spawn.return_value.terminate.assert_not_called()

    @patch("playdroid.runtime.time.sleep", return_value=None)
    @patch("playdroid.runtime.time.monotonic", side_effect=[0, 0, 60, 60])
    def test_start_deadline(self, clock, sleep):
        spawn = Mock()
        spawn.return_value.poll.return_value = None
        self.invoke(["start"], [result("Session: STOPPED")], [STATUS], 5, "timeout", spawn)
        spawn.return_value.terminate.assert_called_once_with()

    def test_unknown_never_starts(self):
        spawn = Mock()
        self.invoke(["start"], [result("unknown")], [STATUS], 3, "unknown", spawn)
        spawn.assert_not_called()

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "example game.apk"
        self.inspect = ["inspect", str(self.path)]
        self.install = ["install", str(self.path), "--yes"]
        self.request = call(["waydroid", "app", "install", str(self.path)], 180)

    def fixture(self, *abis):
        with ZipFile(self.path, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"synthetic")
            for abi in abis:
                archive.writestr(f"lib/{abi}/libgame.so", b"")

    def test_abis(self):
        for abis, hint in [
            ([], "unknown"), (["x86"], "32-bit"), (["arm64-v8a"], "unsupported"),
            (["x86_64"], "Candidate"), (["x86_64", "armeabi-v7a"], "Candidate"),
        ]:
            self.fixture(*abis)
            data = self.invoke(self.inspect, [], [], 0, "inspected")
            self.assertEqual(data["abis"], sorted(abis))
            self.assertIn(hint, data["warnings"][0])

    def test_bad_files(self):
        with ZipFile(self.path, "w") as archive:
            archive.writestr("other", b"")
        self.invoke(self.install, [], [], 2, "missing_manifest")
        self.path.write_bytes(b"corrupt" * 20)
        self.invoke(self.install, [], [], 2, "invalid_apk")
        self.fixture("x86_64")
        for limit in ("MAX_SIZE", "MAX_ENTRIES", "MAX_DIRECTORY"):
            with patch.object(apk, limit, 1):
                self.invoke(self.install, [], [], 2, "invalid_apk")
        link = self.path.with_name("linked.apk")
        link.symlink_to(self.path)
        self.invoke(["inspect", str(link)], [], [], 2, "invalid_apk")

    def test_cancel(self):
        self.fixture()
        self.invoke(self.install[:-1], [], [], 2, "cancelled")

    def test_changed_file(self):
        self.fixture()

        def mutate(argv, timeout):
            self.path.write_bytes(b"changed" * 10)
            return result(READY if argv[-1] == "status" else "")

        self.invoke(self.install, mutate, [STATUS, LIST], 2, "file_changed")

    def test_new_and_ambiguous(self):
        self.fixture()
        for before, added in [(APPS, []), ("", ["com.example.one", "com.example.two"]),
                              ("Name: Example\npackageName: com.example.one", ["com.example.two"])]:
            replies = [result(READY), result(before), result(), result(READY), result(APPS)]
            data = self.invoke(self.install, replies, [STATUS, LIST, self.request, STATUS, LIST],
                               0, "install_requested")
            self.assertEqual(data["added_packages"], added)

    def test_rejected(self):
        self.fixture()
        self.invoke(self.install, [result(READY), result(), result("Failure")],
                    [STATUS, LIST, self.request], 4, "install_failed")

    def test_timeout_refreshes_once(self):
        self.fixture()
        replies = [result(READY), result(), subprocess.TimeoutExpired([], 180),
                   result(READY), result(APPS)]
        data = self.invoke(self.install, replies, [STATUS, LIST, self.request, STATUS, LIST],
                           5, "timeout")
        self.assertEqual(len(data["apps"]), 2)
