"""Optional Qt desktop library."""

from datetime import datetime
from functools import partial
from html import escape
import os
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTabBar, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .apk import inspect, process_apk
from .library import database_path, library
from .runner import run
from .runtime import Failure, execute


class Job(QThread):
    def __init__(self, window, action, target, stamp):
        super().__init__(window)
        self.action, self.target, self.stamp = action, target, stamp
        self.path = window.path
        self.runner = window.runner or partial(run, cancelled=self.isInterruptionRequested)
        self.rows = self.error = None
        self.data = {}
        self.message = ""

    def invoke(self, argv, timeout):
        if self.isInterruptionRequested():
            raise InterruptedError
        return self.runner(argv, timeout)

    def run(self):
        changes = {}
        try:
            if self.action == "inspect":
                self.stamp = inspect(Path(self.target), self.data)
                return
            if self.action in ("favorite", "note"):
                changes[self.action] = self.target
            elif self.action == "install":
                _, self.message = process_apk("install", self.target, self.data, self.invoke,
                                              lambda _: True, expected=self.stamp)
                changes["apps"] = self.data["apps"]
            else:
                _, self.message = execute(self.action, self.target, self.data, self.invoke)
                if self.action == "list":
                    changes["apps"] = self.data["apps"]
                else:
                    changes["launched"] = self.target
        except Failure as exc:
            self.error = exc.code
            self.message = str(exc)
            if self.action != "list":
                return
        try:
            self.rows = library(self.path, **changes)
        except (sqlite3.Error, OSError):
            self.error = "storage"
            self.message += " Cannot access the library. Check its version and permissions."


class Window(QWidget):
    def __init__(self, path=None, runner=None):
        super().__init__()
        self.path = path or database_path()
        self.runner = runner
        self.job = None
        self.online = self.closing = False
        self.rows = []
        self.setWindowTitle("PlayDroid")
        self.resize(920, 600)
        self.setStyleSheet("""
            QWidget { background: #10151c; color: #eaf0f5; font-size: 14px; }
            QLabel#brand { font-size: 26px; font-weight: bold; }
            QLabel#status { color: #b7c8d9; }
            QPushButton, QLineEdit, QTabBar::tab {
                padding: 9px 14px; border: 2px solid transparent;
                background: #222e3b; border-radius: 6px; }
            QPushButton:hover, QTabBar::tab:hover { background: #34465a; }
            QPushButton#play:enabled, QTabBar::tab:selected {
                background: #72e5be; color: #10231f; font-weight: bold; }
            QPushButton:disabled { color: #91a0ae; background: #1a212b; }
            QTabBar::tab { margin-right: 4px; }
            QTableWidget { border: 2px solid #263340; background: #161e28;
                selection-background-color: #284c52; selection-color: white; }
            QHeaderView::section { padding: 9px; background: #202c38;
                color: #c2cfde; border: none; }
            QPushButton:focus, QLineEdit:focus, QTableWidget:focus,
            QTabBar:focus::tab:selected { border: 2px solid #ffbc69; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)
        header = QHBoxLayout()
        brand = QLabel("PlayDroid")
        brand.setObjectName("brand")
        header.addWidget(brand)
        header.addStretch()
        self.retry = QPushButton("Recheck")
        self.retry.clicked.connect(lambda: self.begin("list"))
        self.install = QPushButton("Install APK…")
        self.install.clicked.connect(self.pick)
        header.addWidget(self.retry)
        header.addWidget(self.install)
        layout.addLayout(header)
        self.status = QLabel()
        self.status.setObjectName("status")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.setup = QLabel(
            '<h2>Connect to Waydroid</h2>'
            '<p>1. <a style="color:#72e5be" href="https://docs.waydro.id/usage/install-on-desktops">'
            'Install and initialize Waydroid</a> on this desktop.</p>'
            '<p>2. Run <b>playdroid start</b> in a separate terminal.</p>'
            '<p>3. Select <b>Recheck</b> to load your Android apps.</p>'
        )
        self.setup.setAlignment(Qt.AlignCenter)
        self.setup.setWordWrap(True)
        self.setup.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.setup.setOpenExternalLinks(True)
        self.setup.hide()
        layout.addWidget(self.setup, 1)
        self.tabs = QTabBar()
        for title in ("All apps", "Favorites", "Recent"):
            self.tabs.addTab(title)
        self.tabs.currentChanged.connect(self.render)
        layout.addWidget(self.tabs)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search names or package IDs")
        self.search.setAccessibleName("Search apps")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.render)
        layout.addWidget(self.search)
        self.table = QTableWidget(0, 3)
        self.table.setAccessibleName("Android apps")
        self.table.setHorizontalHeaderLabels(["App", "Package ID", "Last requested"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setTabKeyNavigation(False)
        self.table.itemSelectionChanged.connect(self.controls)
        self.table.itemActivated.connect(lambda _: self.play.click())
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.count = QLabel()
        footer.addWidget(self.count)
        footer.addStretch()
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self.interrupt)
        self.note = QPushButton("Test note…")
        self.note.clicked.connect(self.edit_note)
        self.favorite = QPushButton("Add favorite")
        self.play = QPushButton("Play")
        self.play.setObjectName("play")
        for button, action in ((self.favorite, "favorite"), (self.play, "play")):
            button.clicked.connect(lambda checked=False, a=action: self.begin(a, self.selected()))
        for button in (self.cancel, self.note, self.favorite, self.play):
            footer.addWidget(button)
        layout.addLayout(footer)
        self.begin("list")

    def selected(self):
        item = self.table.item(self.table.currentRow(), 1)
        return item.text() if item else None

    def controls(self):
        package = self.selected()
        idle = self.job is None
        self.retry.setEnabled(idle)
        self.install.setEnabled(idle and self.online)
        self.play.setEnabled(idle and self.online and bool(package))
        self.favorite.setEnabled(idle and bool(package))
        self.note.setEnabled(idle and bool(package))
        pinned = any(r["package"] == package and r["favorite"] for r in self.rows)
        self.favorite.setText("Remove favorite" if pinned else "Add favorite")
        self.cancel.setVisible(not idle and self.job.action not in ("favorite", "note"))

    def render(self):
        selected = self.selected()
        query = self.search.text().casefold().strip()
        rows = [r for r in self.rows if query in r["label"].casefold() or query in r["package"].casefold()]
        if self.tabs.currentIndex() == 1:
            rows = [r for r in rows if r["favorite"]]
        elif self.tabs.currentIndex() == 2:
            rows = sorted((r for r in rows if r["last_requested_at"]),
                          key=lambda r: r["last_requested_at"], reverse=True)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        current = 0
        for i, row in enumerate(rows):
            if row["package"] == selected:
                current = i
            label = ("★  " if row["favorite"] else "") + row["label"]
            stamp = row["last_requested_at"]
            date = datetime.fromtimestamp(stamp / 1e9).strftime("%Y-%m-%d %H:%M") if stamp else "—"
            for col, text in enumerate((label, row["package"], date)):
                item = QTableWidgetItem(text)
                item.setToolTip(f"<p>{escape(text)}</p>")
                self.table.setItem(i, col, item)
        if rows:
            self.table.setCurrentCell(current, 0)
        self.table.blockSignals(False)
        self.count.setText(f"{len(rows)} shown" if rows else "No apps to show")
        self.controls()

    def edit_note(self):
        package = self.selected()
        current = next(r["test_note"] for r in self.rows if r["package"] == package) or ""
        text, accepted = QInputDialog.getMultiLineText(
            self, f"Test note · {package}",
            "Record gameplay, controller input and reconnect results.\n"
            "Clear the text to remove this local note.", current)
        if accepted and text != current:
            self.begin("note", (package, text))

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select an APK", "", "Android packages (*.apk *.APK)")
        if path:
            self.begin("inspect", path)

    def begin(self, action, target=None, stamp=None):
        if self.job:
            return
        if action == "install" and stamp is None:
            raise ValueError("Installation requires a preview")
        self.cancelling = False
        self.job = Job(self, action, target, stamp)
        self.job.finished.connect(self.complete)
        if action not in ("favorite", "note"):
            self.status.setText({"list": "Checking Waydroid…", "play": "Requesting launch…",
                                 "inspect": "Inspecting APK…", "install": "Installing APK…"}[action])
        self.controls()
        self.job.start()

    def complete(self):
        job, self.job = self.job, None
        job.deleteLater()
        if self.closing:
            self.close()
            return
        if job.rows is not None:
            self.rows = job.rows
        if job.action == "list":
            self.online = not job.error
            setup = not self.rows and job.error in (
                "missing_runtime", "setup_required", "stopped", "starting", "unknown")
            self.setup.setVisible(setup)
            for control in (self.tabs, self.search, self.table, self.count, self.note, self.favorite, self.play):
                control.setVisible(not setup)
        elif job.error and job.action in ("install", "play"):
            self.online = False
        if job.error:
            hint = {
                "missing_runtime": "Install and initialize Waydroid, then recheck.",
                "stopped": "Run playdroid start in a dedicated terminal, then recheck.",
                "setup_required": "Follow docs.waydro.id to initialize Waydroid, then recheck.",
            }.get(job.error, job.message)
            self.status.setText(hint + (" Showing cached apps." if self.rows and not self.online else ""))
        elif job.message:
            self.status.setText(job.message)
        self.render()
        if job.action == "inspect" and not job.error:
            if self.cancelling:
                self.status.setText("Inspection cancelled.")
                return
            target, stamp = job.target, job.stamp
            info = job.data
            dialog = QMessageBox(self)
            dialog.setWindowTitle("Confirm installation")
            dialog.setTextFormat(Qt.PlainText)
            dialog.setText(f"Install {info['filename']}?  ({info['size']:,} bytes)")
            dialog.setInformativeText(
                f"ABIs: {', '.join(info['abis']) or 'none detected'}\nBaseline: {info['baseline']}\n\n"
                + "\n".join(info["warnings"]))
            dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
            dialog.setDefaultButton(QMessageBox.Cancel)
            if dialog.exec() == QMessageBox.Yes:
                self.begin("install", target, stamp)
            else:
                self.status.setText("Installation cancelled.")

    def interrupt(self):
        if self.job:
            self.cancelling = True
            self.job.requestInterruption()
            self.status.setText("Cancelling… Check Android for changes already requested.")

    def closeEvent(self, event):
        if self.job:
            self.closing = True
            self.interrupt()
            event.ignore()
        else:
            event.accept()


def launch():
    if not (os.getenv("WAYLAND_DISPLAY") or os.getenv("QT_QPA_PLATFORM") == "offscreen"):
        raise Failure(3, "missing_display", "Open PlayDroid in a Wayland desktop session.")
    app = QApplication(["playdroid"])
    window = Window()
    window.show()
    app.exec()
