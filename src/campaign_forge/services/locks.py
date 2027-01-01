"""Which runs are executing, known to every process that works on the same data.

A run is executed by the process that started it: a server or the command line (ADR-082).
Another one on the same folder sees only its record, and "running" there can also mean that
the process died. A file lock tells the two apart: the operating system ends it with its
process, however that ends. So nothing has to be written while a run executes, and a crash is
seen at once (ADR-052).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO

from ..exceptions import RunStateError
from ..logging_config import get_logger

ELSEWHERE = "Run {} is executing in another process on the same data. Wait, or cancel it there."

_log = get_logger("locks")

#: Another process may hold the lock for a moment, only to see whether it is free.
_ATTEMPTS = 10
_PAUSE_SECONDS = 0.02

if sys.platform == "win32":
    import msvcrt

    def _lock(file: BinaryIO) -> bool:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
        return True

    def _unlock(file: BinaryIO) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(file: BinaryIO) -> bool:
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def _unlock(file: BinaryIO) -> None:
        fcntl.flock(file.fileno(), fcntl.LOCK_UN)


class RunLock:
    """The right to execute one run, until :meth:`release` or the end of the process."""

    def __init__(self, path: Path, file: BinaryIO) -> None:
        self._path = path
        self._file = file

    def release(self) -> None:
        # Where an open file can be deleted, it goes while it is locked: nobody can then lock
        # a file that is about to go. Windows deletes it only when nobody has it open.
        with contextlib.suppress(PermissionError):
            self._path.unlink(missing_ok=True)
        _unlock(self._file)
        self._file.close()
        with contextlib.suppress(PermissionError):
            if sys.platform == "win32":
                self._path.unlink(missing_ok=True)


class RunLocks:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    @classmethod
    def beside(cls, database: Path) -> RunLocks:
        """The locks of everybody who works with this database."""
        return cls(database.with_name(f"{database.name}.running"))

    def acquire(self, run_id: str) -> RunLock | None:
        """The lock of a run, or ``None`` if another process is executing it.

        Raises:
            OSError: if the lock cannot be made, for example without the right to its folder.
        """
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{run_id}.lock"
        refused: PermissionError | None = None
        for attempt in range(_ATTEMPTS):
            if attempt:
                time.sleep(_PAUSE_SECONDS)
            try:
                file = path.open("ab")
            except PermissionError as exc:  # or Windows is still deleting the old one
                refused = exc
                continue
            refused = None
            with contextlib.suppress(PermissionError):  # the same, for the look at the path
                if _lock(file) and _is_at(file, path):
                    return RunLock(path, file)
            file.close()
        if refused is not None:
            raise refused
        return None

    @contextlib.contextmanager
    def hold(self, run_id: str) -> Iterator[None]:
        """Execute a run in the command line, so that a server on the same data sees it.

        If the lock cannot be made, the run goes on with a warning: it is then not protected.

        Raises:
            RunStateError: if another process is executing the run.
        """
        try:
            lock = self.acquire(run_id)
        except OSError as exc:
            _log.warning("other programs cannot see that run %s is executing: %s", run_id, exc)
            yield
            return
        if lock is None:
            raise RunStateError(ELSEWHERE.format(run_id))
        try:
            yield
        finally:
            lock.release()

    def held(self, run_id: str) -> bool:
        """Whether any process is executing the run, this one included."""
        try:
            file = (self._folder / f"{run_id}.lock").open("rb+")
        except (FileNotFoundError, PermissionError):
            return False
        with file:
            if not _lock(file):
                return True
            _unlock(file)
        return False

    def any_held(self) -> bool:
        return any(self.held(path.stem) for path in self._folder.glob("*.lock"))

    def remove(self) -> None:
        """Remove what crashed processes left. Only if nobody executes a run."""
        shutil.rmtree(self._folder, ignore_errors=True)


def _is_at(file: BinaryIO, path: Path) -> bool:
    """Whether ``path`` still leads to ``file``, and was not deleted since it was opened."""
    try:
        return os.path.samestat(os.fstat(file.fileno()), path.stat())
    except FileNotFoundError:
        return False
