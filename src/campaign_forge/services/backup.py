"""One file with everything a user keeps, and the way back (ADR-065).

The file is a ZIP archive with the database, the runs that are stored as files, and the
briefs that ``run`` and ``batch`` saved. ``manifest.json`` in it names each file with its size
and hash.

* **While the server runs.** The database is copied at one moment. The runs come after it: a
  run that is newer than the database loses nothing, because a campaign takes over what its
  run has finished whenever it is read.
* **No secrets.** Settings and keys are in the environment and not in here. A key that somebody
  typed into a text is replaced, and nobody is signed in after a restore.
* **Checked.** A backup is read again before it counts as made, and before it is restored.
* **Nothing is lost by a restore.** What was there is renamed and stays beside the new data.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from ..config import Settings
from ..exceptions import ConflictError, NotFoundError, StorageError
from ..orchestration.state import RUN_ID_PATTERN
from ..orchestration.store import JsonFileRunStore
from ..security.redaction import redact
from ..storage.snapshot import check_snapshot, holds_data, is_open, snapshot
from .locks import RunLocks

#: Raised when an older version could not restore the file.
FORMAT = 1
_MANIFEST = "manifest.json"
_DATABASE = "database.db"
_RUNS, _BRIEFS = "runs/", "briefs/"
#: What ``CampaignResult.save`` writes. Other files in that folder are not ours.
_BRIEF_NAME = r"\d{8}-\d{6}_[a-z0-9-]+\.(?:md|json)"
_NAMES = re.compile(
    rf"{re.escape(_DATABASE)}|{_BRIEFS}{_BRIEF_NAME}"
    rf"|{_RUNS}[A-Za-z0-9_-]+/[A-Za-z0-9_-]+/{RUN_ID_PATTERN.strip('^$')}\.json"
)
#: What SQLite keeps beside a database that is, or was, in use.
_LOGS = ("-wal", "-shm")
_CHUNK = 1_000_000


class _File(BaseModel):
    size: int = Field(ge=0)
    sha256: str


class Manifest(BaseModel):
    """What a backup holds."""

    format: int
    version: str
    created_at: datetime
    files: dict[str, _File]

    def _count(self, folder: str, suffix: str = "") -> int:
        return sum(name.startswith(folder) and name.endswith(suffix) for name in self.files)

    @property
    def has_database(self) -> bool:
        return _DATABASE in self.files

    @property
    def runs(self) -> int:
        """Runs in files of their own. Those of ``CF_RUN_STORE=sqlite`` are in the database."""
        return self._count(_RUNS)

    @property
    def briefs(self) -> int:
        return self._count(_BRIEFS, ".md")


@dataclass(frozen=True)
class Restored:
    manifest: Manifest
    #: Where the data is that was there before.
    kept: tuple[Path, ...]


# --------------------------------------------------------------------------- #
# Making one
# --------------------------------------------------------------------------- #
def default_name() -> str:
    return f"campaign-forge-{_stamp()}.zip"


def create_backup(settings: Settings, target: Path, *, version: str) -> Manifest:
    """Write everything that ``settings`` point to into ``target``.

    ``version`` is that of the program, for the person who finds the file later.

    Raises:
        ConflictError: if ``target`` exists.
        NotFoundError: if there is nothing to save.
        StorageError: if something cannot be read or written, or is from a newer version.
    """
    if target.exists():
        raise ConflictError(f"{target} exists already, and a backup is never overwritten.")
    clean = _cleaner(settings.secret_values())
    with _file_errors(), _folder_beside(target) as folder:
        part = folder / "backup.zip"
        files: dict[str, _File] = {}
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
            if settings.memory_db.is_file():
                copy = folder / _DATABASE
                snapshot(settings.memory_db, copy, clean)
                archive.write(copy, _DATABASE)
                files[_DATABASE] = _described(copy)
            for name, raw in _texts(settings):
                # Bytes that are no UTF-8 come out as they went in.
                text = clean(raw.decode("utf-8", "surrogateescape"))
                raw = text.encode("utf-8", "surrogateescape")
                archive.writestr(name, raw)
                files[name] = _File(size=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            if not files:
                raise NotFoundError("There is nothing to save: no database, runs or briefs.")
            manifest = Manifest(
                format=FORMAT,
                version=version,
                created_at=datetime.now(timezone.utc),
                files=files,
            )
            archive.writestr(_MANIFEST, manifest.model_dump_json(indent=2))
        check_backup(part)
        part.chmod(0o600)  # campaigns are nobody else's business
        os.replace(part, target)
    return manifest


def _texts(settings: Settings) -> Iterator[tuple[str, bytes]]:
    for name, raw in JsonFileRunStore(settings.runs_dir).files():
        yield _RUNS + name, raw
    if settings.output_dir.is_dir():
        for path in sorted(settings.output_dir.iterdir()):
            if re.fullmatch(_BRIEF_NAME, path.name) and path.is_file():
                yield _BRIEFS + path.name, path.read_bytes()


def _cleaner(secrets: Iterable[str]) -> Callable[[str], str]:
    # In JSON some characters are written in another way, such as a quotation mark.
    known = {form for secret in secrets for form in (secret, json.dumps(secret)[1:-1])}
    return lambda text: redact(text, known)


# --------------------------------------------------------------------------- #
# Checking and restoring one
# --------------------------------------------------------------------------- #
def check_backup(source: Path) -> Manifest:
    """Read all of a backup and compare it with its manifest.

    Raises:
        NotFoundError: if there is no such file.
        StorageError: if it is damaged, no backup, or from a newer version.
    """
    with tempfile.TemporaryDirectory(prefix="campaign-forge-") as folder:
        return _unpack(source, Path(folder), only_database=True)


def restore_backup(settings: Settings, source: Path, *, replace: bool = False) -> Restored:
    """Put the data of a backup where ``settings`` point to.

    Nothing is changed unless all of the backup is good. What was there before is renamed.

    Raises:
        ConflictError: if there is data and ``replace`` is false, or a program uses it.
        NotFoundError, StorageError: as in :func:`check_backup`.
    """
    with _file_errors(), _folder_beside(settings.memory_db) as folder:
        manifest = _unpack(source, folder)
        database = settings.memory_db
        locks = RunLocks.beside(database)
        if locks.any_held() or (database.is_file() and is_open(database)):
            raise ConflictError(
                f"{database} is in use. Stop the server and every other program that uses it."
            )
        moves: list[tuple[Path, Path]] = []
        found: list[str] = []
        if manifest.has_database:
            moves.append((folder / _DATABASE, database))
            if database.is_file() and holds_data(database):
                found.append(str(database))
        if manifest.runs:
            moves.append((folder / _RUNS, settings.runs_dir))
            if any(True for _ in JsonFileRunStore(settings.runs_dir).files()):
                found.append(str(settings.runs_dir))
        for name in manifest.files:
            if name.startswith(_BRIEFS):
                brief = settings.output_dir / name.removeprefix(_BRIEFS)
                if not brief.exists():
                    moves.append((folder / name, brief))
                elif brief.read_bytes() != (folder / name).read_bytes():
                    moves.append((folder / name, brief))
                    found.append(str(brief))
        if found and not replace:
            raise ConflictError(
                f"There is data already: {', '.join(found)}. Nothing was changed. To use the "
                "backup in its place, add --replace; the present data is then renamed and kept."
            )
        kept = _move_in(moves)
        locks.remove()  # they were about the runs that are gone now
        return Restored(manifest, kept)


def _move_in(moves: Iterable[tuple[Path, Path]]) -> tuple[Path, ...]:
    """Do all of the moves or none. Returns the new names of what was in the way."""
    suffix = f".replaced-{_stamp()}"
    done: list[tuple[Path, Path]] = []
    kept = []
    try:
        for new, target in moves:
            target.parent.mkdir(parents=True, exist_ok=True)
            # A log that a crash left behind goes too: SQLite would write it into the new file.
            for old in (target, *(target.with_name(target.name + end) for end in _LOGS)):
                if old.exists():
                    aside = old.with_name(old.name + suffix)
                    os.rename(old, aside)
                    done.append((old, aside))
                    kept.append(aside)
            shutil.move(new, target)  # the runs may be on another disk
            done.append((new, target))
    except OSError:
        for before, after in reversed(done):
            shutil.move(after, before)
        raise
    return tuple(kept)


def _unpack(source: Path, folder: Path, *, only_database: bool = False) -> Manifest:
    """Check every file of a backup, and write them (or only the database) into ``folder``."""
    if not source.is_file():
        raise NotFoundError(f"There is no backup {source}.")
    try:
        with zipfile.ZipFile(source) as archive:
            manifest = _manifest(archive)
            for name, expected in manifest.files.items():
                target = folder / name if name == _DATABASE or not only_database else None
                _extract(archive, name, expected, target)
    except (zipfile.BadZipFile, zlib.error, KeyError, EOFError, ValueError, RuntimeError) as exc:
        raise StorageError(f"{source} is damaged, or no backup of Campaign Forge.") from exc
    if manifest.has_database:
        check_snapshot(folder / _DATABASE)
    return manifest


def _manifest(archive: zipfile.ZipFile) -> Manifest:
    raw = json.loads(archive.read(_MANIFEST))
    if isinstance(raw, dict) and isinstance(raw.get("format"), int) and raw["format"] > FORMAT:
        raise StorageError("A newer version of Campaign Forge wrote it. Upgrade to use it.")
    manifest = Manifest.model_validate(raw)
    names = [name for name in archive.namelist() if name != _MANIFEST]
    # Exactly the names that a backup has: none that leads out of the folder.
    if sorted(names) != sorted(manifest.files) or not all(map(_NAMES.fullmatch, names)):
        raise ValueError("other files than in the manifest")
    return manifest


def _extract(archive: zipfile.ZipFile, name: str, expected: _File, target: Path | None) -> None:
    digest, size = hashlib.sha256(), 0
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
    with archive.open(name) as packed, open(target or os.devnull, "wb") as plain:
        while chunk := packed.read(_CHUNK):
            size += len(chunk)
            if size > expected.size:
                break
            digest.update(chunk)
            plain.write(chunk)
    if (size, digest.hexdigest()) != (expected.size, expected.sha256):
        raise ValueError(f"{name} is not what it was")


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #
@contextmanager
def _folder_beside(target: Path) -> Iterator[Path]:
    """A temporary folder on the same disk as ``target``, so a file moves there at once."""
    target.absolute().parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".backup-", dir=target.absolute().parent) as folder:
        yield Path(folder)


@contextmanager
def _file_errors() -> Iterator[None]:
    try:
        yield
    except OSError as exc:
        raise StorageError(f"A file cannot be read or written: {exc}.") from exc


def _described(path: Path) -> _File:
    with path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()  # Python 3.11
    return _File(size=path.stat().st_size, sha256=digest)


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
