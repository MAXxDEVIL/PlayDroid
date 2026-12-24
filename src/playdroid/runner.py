"""Bound both output streams and elapsed time for Linux subprocesses."""

import os
import selectors
import subprocess
import time

MAX_OUTPUT = 1024 * 1024


class OutputLimitExceeded(Exception):
    pass


def run(argv, timeout, *, cancelled=None):
    deadline = time.monotonic() + timeout
    stdout, stderr = bytearray(), bytearray()
    with subprocess.Popen(
        argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    ) as proc, selectors.DefaultSelector() as pipes:
        try:
            pipes.register(proc.stdout, selectors.EVENT_READ, stdout)
            pipes.register(proc.stderr, selectors.EVENT_READ, stderr)
            while pipes.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(argv, timeout)
                if cancelled and cancelled():
                    raise InterruptedError
                for key, _ in pipes.select(min(remaining, 0.1) if cancelled else remaining):
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        pipes.unregister(key.fd)
                        continue
                    if len(stdout) + len(stderr) + len(chunk) > MAX_OUTPUT:
                        raise OutputLimitExceeded
                    key.data.extend(chunk)
            while True:
                if cancelled and cancelled():
                    raise InterruptedError
                remaining = deadline - time.monotonic()
                try:
                    status = proc.wait(timeout=min(0.1, remaining) if cancelled else remaining)
                    break
                except subprocess.TimeoutExpired:
                    if not cancelled or time.monotonic() >= deadline:
                        raise
        finally:
            if proc.poll() is None:
                proc.kill()
    return subprocess.CompletedProcess(argv, status, stdout.decode(), stderr.decode())
