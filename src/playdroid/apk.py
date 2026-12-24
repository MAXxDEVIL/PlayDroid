"""Offline checks for standalone APK packaging, without extracting entries."""

import os
from pathlib import Path
import re
import stat
import struct
import zipfile

from .runtime import Failure, command, execute

MAX_SIZE = 2 * 1024**3
MAX_ENTRIES = 32768
MAX_DIRECTORY = 4 * 1024**2


def identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 22 <= info.st_size <= MAX_SIZE:
        raise Failure(2, "invalid_apk", "Choose a regular, non-symlink APK up to 2 GiB.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def check_directory(stream, size):
    # Bound the central directory before ZipFile allocates its entry objects.
    stream.seek(max(0, size - 65535 - 22 - 20))
    tail = stream.read(65535 + 22 + 20)
    pos = tail.rfind(b"PK\x05\x06")
    if pos < 0:
        raise ValueError
    disk, start, local, total, length, offset, comment = struct.unpack_from("<4H2IH", tail, pos + 4)
    if (disk or start or local != total or total > MAX_ENTRIES or length > MAX_DIRECTORY
            or pos + 22 + comment != len(tail) or offset + length != size - comment - 22
            or (pos >= 20 and tail[pos - 20:pos - 16] == b"PK\x06\x07")):
        raise ValueError
    return total


def inspect(path, data):
    if path.suffix.lower() != ".apk" or not path.name.isprintable():
        raise Failure(2, "invalid_apk", "Select one standalone .apk file. Bundles are unsupported.")
    try:
        stamp = identity(path)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
            count = check_directory(stream, stamp[2])
            with zipfile.ZipFile(stream) as archive:
                entries = archive.infolist()
                names = set(archive.namelist())
                if len(entries) != count or len(names) != count or any(
                    e.filename != e.orig_filename or not e.filename.isprintable()
                    or e.flag_bits & 1 or e.header_offset < 0 for e in entries
                ):
                    raise ValueError
        if identity(path) != stamp:
            raise ValueError
    except (OSError, ValueError, struct.error, zipfile.BadZipFile, NotImplementedError):
        raise Failure(2, "invalid_apk", "Unreadable, malformed or unsupported APK archive.")
    if "AndroidManifest.xml" not in names:
        raise Failure(2, "missing_manifest", "Missing AndroidManifest.xml. Select a standalone APK.")
    abis = sorted({match[1] for name in names
                   if (match := re.fullmatch(r"lib/([^/]+)/[^/]+\.so", name))})
    if "x86_64" in abis:
        hint = "Candidate for testing on x86_64. Gameplay unverified."
    elif "x86" in abis:
        hint = "Check guest support for 32-bit x86."
    elif abis and set(abis) <= {"arm64-v8a", "armeabi-v7a", "armeabi"}:
        hint = "ARM-only: unsupported on this baseline. Look for an official x86_64 or universal build."
    else:
        hint = "Compatibility unknown. No recognized x86 candidate."
    data.update(filename=path.name, size=stamp[2], abis=abis, baseline="x86_64 (assumed)",
                warnings=[hint, "Packaging only. Safety and standalone completeness are unverified."])
    return stamp


def process_apk(action, filename, data, runner, confirm, *, expected=None):
    path = Path(filename).absolute()
    stamp = inspect(path, data)
    if action == "inspect":
        return "inspected", "Inspection complete."
    if expected is not None and expected != stamp:
        raise Failure(2, "file_changed", "APK changed after preview. Select it again.")
    if not confirm(data):
        raise Failure(2, "cancelled", "Installation cancelled. Confirm explicitly to install.")
    before = {}
    execute("list", None, before, runner)
    try:
        if identity(path) != stamp:
            raise Failure(2, "file_changed", "APK changed. Inspect it again.")
    except OSError:
        raise Failure(2, "file_changed", "APK unavailable. Select it again.")
    try:
        output = command(runner, "app", "install", str(path), timeout=180)
    except Failure as exc:
        if exc.code != "timeout":
            raise
        try:
            execute("list", None, data, runner)
        except Failure as refresh:
            data["refresh_error"] = refresh.code
        raise Failure(5, "timeout", "Install timed out. Check playdroid list before retrying.")
    if output.strip().lower() not in ("", "success"):
        raise Failure(4, "install_failed", "Unexpected installer response. Check Waydroid logs.")
    after = {}
    try:
        execute("list", None, after, runner)
    except Failure as exc:
        raise Failure(exc.exit_code, "refresh_failed", "Install requested. Run playdroid list before retrying.")
    added = {a["package"] for a in after["apps"]} - {a["package"] for a in before["apps"]}
    data["added_packages"] = sorted(added)
    if expected is not None:
        data["apps"] = after["apps"]
    if len(added) == 1:
        return "install_requested", f"New package observed: {data['added_packages'][0]}."
    return "install_requested", "Cannot identify a unique new package or verify an update."
