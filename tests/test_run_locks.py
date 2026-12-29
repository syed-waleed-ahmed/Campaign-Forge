"""File locks that say which process executes a run."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from campaign_forge.services import locks
from campaign_forge.services.locks import RunLocks


def test_a_run_has_one_holder(tmp_path: Path) -> None:
    mine, theirs = RunLocks(tmp_path / "running"), RunLocks(tmp_path / "running")
    assert not theirs.held("run-1")
    lock = mine.acquire("run-1")
    assert lock is not None
    assert theirs.held("run-1") and theirs.acquire("run-1") is None
    assert not theirs.held("run-2")
    lock.release()
    assert not theirs.held("run-1") and list((tmp_path / "running").iterdir()) == []
    again = theirs.acquire("run-1")
    assert again is not None
    again.release()


def test_a_killed_process_holds_nothing(tmp_path: Path) -> None:
    code = (
        "import sys, time; from pathlib import Path\n"
        "from campaign_forge.services.locks import RunLocks\n"
        "lock = RunLocks(Path(sys.argv[1])).acquire('run-1')\n"
        "print('ready', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path)], stdout=subprocess.PIPE, text=True
    )
    runs = RunLocks(tmp_path)
    try:
        assert process.stdout is not None and process.stdout.readline().strip() == "ready"
        assert runs.held("run-1")
    finally:
        process.kill()
        process.communicate()
    assert not runs.held("run-1")
    lock = runs.acquire("run-1")  # its file is still there and is used again
    assert lock is not None
    lock.release()


def test_a_file_that_was_deleted_meanwhile_is_not_a_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = [False, True]
    monkeypatch.setattr(locks, "_is_at", lambda file, path: answers.pop(0))
    lock = RunLocks(tmp_path).acquire("run-1")
    assert lock is not None and answers == []
    lock.release()
    with (tmp_path / "gone").open("wb") as file:
        monkeypatch.undo()
        assert not locks._is_at(file, tmp_path / "elsewhere")
