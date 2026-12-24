from pathlib import Path
import sqlite3
import tempfile
import unittest

from playdroid.library import library


class LibraryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "library.sqlite3"
        self.apps = [{"package": name, "label": "Example"} for name in ("org.one", "org.two")]
        library(self.path, apps=self.apps)

    def test_restart_outage_and_reinstall(self):
        library(self.path, favorite="org.two")
        library(self.path, launched="org.one")
        one, two = library(self.path)
        self.assertTrue(one["last_requested_at"])
        self.assertFalse(one["favorite"])
        self.assertTrue(two["favorite"])
        self.assertIsNone(two["last_requested_at"])
        self.assertEqual(library(self.path, apps=[]), [])
        self.assertEqual(library(self.path, apps=self.apps), [one, two])

    def test_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError):
            library(self.path, apps=[{"package": "org.bad", "label": None}])
        self.assertEqual(len(library(self.path)), 2)

    def test_note_follows_package_and_can_be_cleared(self):
        note = "USB controller: movement works\nReconnect: didn't respond"
        library(self.path, note=("org.two", note))
        library(self.path, apps=[])
        one, two = library(self.path, apps=self.apps)
        self.assertIsNone(one["test_note"])
        self.assertEqual(two["test_note"], note)
        library(self.path, note=("org.two", ""))
        self.assertIsNone(library(self.path)[1]["test_note"])

    def test_newer_schema(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA user_version = 2")
        db.close()
        with self.assertRaises(sqlite3.DatabaseError):
            library(self.path, apps=[])

