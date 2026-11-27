#!/usr/bin/env python3
"""Prevents two `LuraminaKIT` instances from running against the same Discord token at once.

Unlike a modulesKIT service (which binds a TCP port, so the OS itself refuses
a second instance), the Discord client only makes outbound connections -- nothing
stops a second process from logging in with the same token and receiving every
message a second time, each dispatching its own copy of every command. That
silent double-firing has actually happened (mismatched `.venv`/system-Python
launches left old processes running), and was only caught by manually inspecting
the process list -- this makes that failure loud instead of silent.

The lock is an OS file lock (`flock` on POSIX, `msvcrt.locking` on Windows), not a
PID check: the kernel releases it when the process ends, however it ends, so there
is no stale lock to reclaim, no PID-reuse false positive, and no window between
checking and taking the lock. The PID written in the file is only informative.

@author: Luraminaki
"""

import logging
import os
import sys
from typing import IO, TYPE_CHECKING

if TYPE_CHECKING:
    import pathlib

if sys.platform == "win32":
    import msvcrt  # pylint: disable=import-error  # Windows-only module

    def _lock_exclusively(file: IO[str]) -> None:
        """Lock the file's first byte without waiting (`OSError` if it's held).

        Args:
            file: The lock file, opened for writing.
        """
        _ = file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)

else:
    import fcntl

    def _lock_exclusively(file: IO[str]) -> None:
        """Lock the whole file without waiting (`OSError` if it's held).

        Args:
            file: The lock file, opened for writing.
        """
        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


logger = logging.getLogger(__name__)


def _try_lock(file: IO[str]) -> bool:
    """Take an exclusive, non-blocking lock on an open file.

    Args:
        file: The lock file, opened for writing.

    Returns:
        `True` if the lock was taken, `False` if another process holds it.
    """
    try:
        _lock_exclusively(file)
    except OSError:
        return False
    return True


def _holder(file: IO[str]) -> str:
    """Read the PID the holder of the lock wrote, for the error message.

    Args:
        file: The lock file.

    Returns:
        The holder's PID, or `"unknown"` if it can't be read (Windows forbids
        reading a locked region).
    """
    try:
        _ = file.seek(0)
        return file.read().strip() or "unknown"
    except OSError:
        return "unknown"


class SingleInstanceLock:
    """An OS file lock held for the process's lifetime, released on `__exit__`.

    Usage:
        with SingleInstanceLock(path):
            main(...)

    Raises `SystemExit(1)` on `__enter__` if another live process already holds
    the lock, rather than letting two instances silently run side by side.
    """

    def __init__(self, path: "pathlib.Path") -> None:
        """Prepare the lock, without acquiring it yet.

        Args:
            path: The lock file. Its parent directory must already exist.
        """
        self.path: pathlib.Path = path
        self._file: IO[str] | None = None

    def __enter__(self) -> "SingleInstanceLock":
        """Acquire the lock, aborting the process if another instance holds it.

        Returns:
            `self`, so the lock can be used as a context manager.
        """
        # "a+" creates the file without truncating it: the holder's PID stays readable.
        file = self.path.open("a+", encoding="utf-8")
        if not _try_lock(file):
            holder = _holder(file)
            file.close()
            logger.error(
                "Another instance is already running (PID %s, lock file %s) -- aborting",
                holder,
                self.path,
            )
            sys.exit(1)

        _ = file.seek(0)
        _ = file.truncate()
        _ = file.write(str(os.getpid()))
        file.flush()
        self._file = file
        return self

    def __exit__(self, *_exc_info: object) -> None:
        """Release the lock.

        The file itself is kept: deleting it while another process waits to open it
        would let two processes lock two different files of the same name.

        Args:
            *_exc_info: The exception being propagated, if any (ignored: never suppressed).
        """
        if self._file is None:
            return
        _ = self._file.seek(0)
        _ = self._file.truncate()
        self._file.close()  # closing the file releases the OS lock
        self._file = None
