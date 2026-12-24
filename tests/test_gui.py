"""Optional offscreen tests. Every Android response is synthetic."""

import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from tests.test_cli import APPS, READY, result

HAS_QT = importlib.util.find_spec("PySide6") is not None
if HAS_QT:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox
    from playdroid.gui import Window


@unittest.skipUnless(HAS_QT, "install the gui extra for offscreen tests")
class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "game.apk"
        with ZipFile(self.path, "w") as archive:
            archive.writestr("AndroidManifest.xml", b"synthetic")
        self.runner = Mock(side_effect=[result(READY), result(APPS)])
        self.window = Window(self.path.with_suffix(".db"), self.runner)
        self.window.show()
        self.wait()

    def tearDown(self):
        self.window.close()
        self.wait()

    def wait(self, done=None):
        deadline = time.monotonic() + 4
        while not (done() if done else self.window.job is None):
            self.assertLess(time.monotonic(), deadline)
            QTest.qWait(10)

    def test_navigation_and_layout(self):
        w = self.window
        for width, height in ((1280, 720), (1920, 1080)):
            w.resize(width, height)
            self.app.processEvents()
            for control in (w.install, w.retry, w.tabs, w.table, w.note, w.favorite, w.play):
                self.assertTrue(w.rect().contains(control.geometry()))
                self.assertGreaterEqual(control.width(), control.minimumSizeHint().width())
        w.search.setFocus()
        QTest.keyClick(w.search, Qt.Key_Tab)
        self.assertTrue(w.table.hasFocus())
        QTest.keyClick(w.table, Qt.Key_Down)
        self.assertEqual(w.selected(), "com.example.two")
        w.favorite.click()
        self.wait()
        w.tabs.setCurrentIndex(1)
        self.assertEqual(w.table.rowCount(), 1)
        self.runner.side_effect = [FileNotFoundError()]
        w.retry.click()
        self.wait()
        self.assertFalse(w.play.isEnabled())
        self.assertEqual(w.selected(), "com.example.two")
        self.runner.side_effect = [result(READY), result(APPS)]
        w.retry.click()
        self.wait()
        self.assertTrue(w.play.isEnabled())

    def test_cached_note_edit_and_cancel(self):
        w = self.window
        self.runner.side_effect = [FileNotFoundError()]
        w.retry.click()
        self.wait()
        w.search.setText("two")
        note = "Synthetic: native controller reconnect"
        with patch.object(QInputDialog, "getMultiLineText",
                          side_effect=[(note, True), ("discard", False)]) as dialog:
            w.note.click()
            self.wait()
            w.note.click()
            self.assertEqual(dialog.call_args.args[-1], note)
        self.assertIsNone(w.job)
        self.assertEqual(w.rows[1]["test_note"], note)
        self.assertIsNone(w.rows[0]["test_note"])
        self.assertEqual(self.runner.call_count, 3)
        self.assertFalse(w.play.isEnabled())

    def test_play_once(self):
        w = self.window
        w.search.setText("two")
        self.runner.side_effect = [result(READY), result(APPS), result()]
        w.play.click()
        w.play.click()
        self.wait()
        self.assertEqual(self.runner.call_count, 5)
        self.assertEqual(self.runner.call_args.args[0][-2:], ["launch", "com.example.two"])
        w.search.clear()
        w.tabs.setCurrentIndex(2)
        self.assertEqual(w.table.rowCount(), 1)
        self.assertEqual(w.selected(), "com.example.two")

    def test_setup_and_recheck(self):
        self.runner.side_effect = [FileNotFoundError(), result(READY), result(APPS)]
        self.window.close()
        self.window = Window(self.path.with_suffix(".empty"), self.runner)
        self.window.show()
        self.wait()
        self.assertTrue(self.window.setup.isVisible())
        self.assertFalse(self.window.table.isVisible())
        self.window.retry.click()
        self.wait()
        self.assertFalse(self.window.setup.isVisible())
        self.assertEqual(self.window.table.rowCount(), 2)

    def pick(self, answer):
        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.path), "")), \
                patch.object(QMessageBox, "exec", return_value=answer):
            self.window.install.click()
            self.wait()

    def test_confirmation_and_install(self):
        self.pick(QMessageBox.Cancel)
        self.assertEqual(self.runner.call_count, 2)
        self.runner.side_effect = [result(READY), result(APPS), result(), result(READY),
                                   result(APPS + "Name: Added\npackageName: org.new\n")]
        self.pick(QMessageBox.Yes)
        self.assertEqual(self.window.table.rowCount(), 3)
        self.assertIn("org.new", self.window.status.text())

    def test_slow_install_cancellation(self):
        started = threading.Event()

        def slow(argv, timeout):
            if argv[1] == "status":
                return result(READY)
            if argv[2] == "list":
                return result(APPS)
            started.set()
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if self.window.job.isInterruptionRequested():
                    raise InterruptedError
                time.sleep(0.01)
            return result()

        w = self.window
        self.runner.side_effect = slow
        with patch.object(QMessageBox, "exec", return_value=QMessageBox.Yes):
            w.begin("inspect", str(self.path))
            self.wait(started.is_set)
        QTest.keyClicks(w.search, "two")
        self.assertEqual(w.table.rowCount(), 1)
        w.cancel.click()
        self.wait()
        self.assertIn("cancelled", w.status.text())
        self.assertTrue(w.retry.isEnabled())
