"""Backup, restore and compare: also with a running writer, damage, and a newer version."""

from __future__ import annotations

import json
import sqlite3
import threading
import zipfile
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from campaign_forge.cli import main as cli_main
from campaign_forge.config import Settings, get_settings
from campaign_forge.domain import Scope
from campaign_forge.domain.brand import BrandProfile
from campaign_forge.domain.campaign import BriefDraft
from campaign_forge.exceptions import ConflictError, NotFoundError, StorageError
from campaign_forge.memory import SqliteMemoryStore
from campaign_forge.orchestration.state import RunStatus
from campaign_forge.services import Platform, backup
from campaign_forge.services.backup import Manifest, check_backup, restore_backup
from campaign_forge.services.locks import RunLocks
from campaign_forge.storage import MIGRATIONS, CampaignStore, Database
from campaign_forge.storage.database import applied_to

ME = Scope.local()
THEM = Scope(org_id="api", user_id="key-0123456789abcdef")
BRIEF = BriefDraft(
    product_name="EcoSip Bottle",
    product_description="An insulated bottle that keeps drinks cold for 24 hours.",
    target_audience="Commuters",
    goal="Orders",
    tone="Plain",
    channels=["email"],
)
#: With a character that JSON writes in another way.
KEY = 'signing"key-0123456789'
SAVED = "20261229-101500_ecosip.md"
#: Of the first migration, without the id and the organization.
COLUMNS = (
    "user_id, name, workflow, status, brief_json, skip_steps_json, revision, created_at, updated_at"
)


def _settings(folder: Path, **values: Any) -> Settings:
    paths = {
        "memory_db": folder / "data" / "campaign_forge.db",
        "runs_dir": folder / "data" / "runs",
        "output_dir": folder / "data",
    }
    return Settings(_env_file=None, provider="fake", **{**paths, **values})  # type: ignore[call-arg]


def _backup(settings: Settings, target: Path) -> Manifest:
    return backup.create_backup(settings, target, version="9.9.9")


@pytest.fixture
def full(tmp_path: Path) -> Settings:
    """Two tenants with campaigns, runs, texts, a brand, a note and a session."""
    settings = _settings(tmp_path / "old")
    platform = Platform(settings)
    for scope in (ME, THEM):
        campaign = platform.campaigns.create(
            scope, name=scope.user_id, workflow="email-sequence", brief=BRIEF
        )
        platform.campaigns.generate(scope, campaign.id, revision=1)
    assert platform.runs.wait(60)
    platform.memory.save_brand(ME, BrandProfile(name="EcoSip", voice="Warm."))
    platform.memory.add_document(ME, kind="note", title="Survey", text="Hikers like cold water.")
    platform.sessions.open(ME)
    platform.close()
    (settings.output_dir / SAVED).write_bytes(b"# A brief\r\nin Windows letters: \x80\r\n")
    (settings.output_dir / "notes-of-mine.md").write_text("Not made by this program")
    return settings


def _everything(settings: Settings) -> dict[str, Any]:
    """What a person and a client of the API find."""
    platform = Platform(settings)
    try:
        found: dict[str, Any] = {
            "brand": platform.memory.get_brand(ME, "EcoSip"),
            "note": [hit.document for hit in platform.memory.search(ME, "hikers")],
        }
        for scope in (ME, THEM):
            (line,), _ = platform.campaigns.page(scope, limit=5)
            view = platform.campaigns.view(scope, line.campaign.id)
            assert view.run is not None
            found[scope.user_id] = (
                view.campaign,
                view.run.record,
                [
                    platform.campaigns.versions(scope, line.campaign.id, c.item.id)
                    for c in view.content
                ],
                platform.executions(scope).runs,
            )
        return found
    finally:
        platform.close()


def test_a_backup_brings_everything_back_somewhere_else(full: Settings, tmp_path: Path) -> None:
    file = tmp_path / "away" / "all.zip"
    made = _backup(full, file)
    assert (made.has_database, made.runs, made.briefs) == (True, 2, 1)
    assert made.version == "9.9.9"
    assert check_backup(file) == made
    new = _settings(tmp_path / "new")
    assert restore_backup(new, file).kept == ()
    assert _everything(new) == _everything(full)
    assert (new.output_dir / SAVED).read_bytes() == (full.output_dir / SAVED).read_bytes()
    # Nobody is signed in, a file of the user is none of ours, and nothing is left over.
    with closing(sqlite3.connect(new.memory_db)) as conn:
        assert conn.execute("SELECT count(*) FROM browser_sessions").fetchone() == (0,)
    names = {path.name for path in new.output_dir.iterdir()}
    assert names == {"campaign_forge.db", "runs", SAVED}
    assert [path.name for path in file.parent.iterdir()] == ["all.zip"]


def test_data_is_not_replaced_without_a_word_and_never_lost(full: Settings, tmp_path: Path) -> None:
    file = tmp_path / "all.zip"
    _backup(full, file)
    before = _everything(full)
    platform = Platform(full)
    platform.memory.save_brand(ME, BrandProfile(name="Newer than the backup", voice="Cold."))
    platform.close()
    (full.output_dir / SAVED).write_text("Changed since")

    with pytest.raises(ConflictError, match="--replace") as refused:
        restore_backup(full, file)
    assert SAVED in str(refused.value) and "runs" in str(refused.value)
    assert (full.output_dir / SAVED).read_text() == "Changed since"

    restored = restore_backup(full, file, replace=True)
    assert _everything(full) == before
    kept = {path.name.partition(".replaced-")[0]: path for path in restored.kept}
    assert set(kept) == {"campaign_forge.db", "runs", SAVED}
    assert kept[SAVED].read_text() == "Changed since"
    with closing(SqliteMemoryStore(kept["campaign_forge.db"])) as old:
        assert len(old.list_brands(ME)) == 2
    assert len(list(kept["runs"].rglob("run-*.json"))) == 2


def test_an_empty_database_is_no_obstacle(full: Settings, tmp_path: Path) -> None:
    _backup(full, tmp_path / "all.zip")
    new = _settings(tmp_path / "new")
    Platform(new).close()  # the server was started once
    restore_backup(new, tmp_path / "all.zip")
    assert _everything(new) == _everything(full)


def test_a_database_in_use_is_left_alone(full: Settings, tmp_path: Path) -> None:
    _backup(full, tmp_path / "all.zip")
    platform = Platform(full)
    try:
        with pytest.raises(ConflictError, match="in use. Stop the server"):
            restore_backup(full, tmp_path / "all.zip", replace=True)
        assert platform.memory.get_brand(ME, "EcoSip").voice == "Warm."
        platform.memory.add_document(ME, kind="note", title="Goes on", text="Still works.")
    finally:
        platform.close()


def test_locks_of_runs_stay_where_they_are(full: Settings, tmp_path: Path) -> None:
    """They say which process executes a run, and that is nothing to keep."""
    folder = full.memory_db.with_name("campaign_forge.db.running")
    lock = RunLocks.beside(full.memory_db).acquire("run-1")
    assert lock is not None and [path.name for path in folder.iterdir()] == ["run-1.lock"]
    _backup(full, tmp_path / "all.zip")
    with zipfile.ZipFile(tmp_path / "all.zip") as archive:
        assert not [name for name in archive.namelist() if ".lock" in name or "running" in name]
    with pytest.raises(ConflictError, match="in use. Stop the server"):
        restore_backup(full, tmp_path / "all.zip", replace=True)
    assert folder.is_dir()
    lock.release()
    # What a crash leaves: the record says "running", and the file of the lock is still there.
    (folder / "run-1.lock").touch()
    restored = restore_backup(full, tmp_path / "all.zip", replace=True)
    assert not folder.exists() and not [p for p in restored.kept if "running" in p.name]


def test_a_run_that_was_going_on_can_be_resumed_after_a_restore(
    full: Settings, tmp_path: Path
) -> None:
    platform = Platform(full)
    (line,), _ = platform.campaigns.page(ME, limit=5)
    run = platform.campaigns.view(ME, line.campaign.id).run
    assert run is not None and run.record is not None
    record = run.record.model_copy(update={"status": RunStatus.RUNNING})
    platform.engine.store.save(record)
    lock = RunLocks.beside(full.memory_db).acquire(record.run_id)
    assert lock is not None
    _backup(full, tmp_path / "all.zip")
    lock.release()
    platform.close()

    new = _settings(tmp_path / "new")
    left = new.memory_db.with_name("campaign_forge.db.running") / f"{record.run_id}.lock"
    left.parent.mkdir(parents=True)
    left.touch()
    restore_backup(new, tmp_path / "all.zip")
    platform = Platform(new)
    try:
        view = platform.campaigns.view(ME, line.campaign.id)
        assert view.run is not None and not view.run.running
        platform.runs.resume(record.run_id, scope=ME)
        assert platform.runs.wait(60)
        assert platform.engine.store.load(record.run_id, ME).status is RunStatus.COMPLETED
    finally:
        platform.close()


def test_a_backup_shows_one_moment_while_others_write(full: Settings, tmp_path: Path) -> None:
    """Each transaction adds two campaigns. No backup may have only one of them."""
    stop = threading.Event()
    written = 0

    def write() -> None:
        nonlocal written
        with closing(sqlite3.connect(full.memory_db, isolation_level=None, timeout=20)) as conn:
            while not stop.is_set():
                conn.execute("BEGIN IMMEDIATE")
                for half in ("a", "b"):
                    conn.execute(
                        f"INSERT INTO campaigns (id, org_id, {COLUMNS}) "
                        f"SELECT ?, 'pairs', {COLUMNS} FROM campaigns WHERE org_id = 'local'",
                        (f"cmp-{written}{half}",),
                    )
                conn.execute("COMMIT")
                written += 1

    writer = threading.Thread(target=write)
    writer.start()
    try:
        sizes = []
        for n in range(4):
            _backup(full, tmp_path / f"{n}.zip")
            restore_backup(_settings(tmp_path / str(n)), tmp_path / f"{n}.zip")
            database = _settings(tmp_path / str(n)).memory_db
            with closing(sqlite3.connect(database)) as conn:
                query = "SELECT count(*) FROM campaigns WHERE org_id = 'pairs'"
                sizes.append(conn.execute(query).fetchone()[0])
    finally:
        stop.set()
        writer.join(20)
    assert all(size % 2 == 0 for size in sizes)
    assert sizes == sorted(sizes) and 0 < sizes[-1] <= 2 * written


def test_a_key_in_a_text_does_not_go_into_the_file(full: Settings, tmp_path: Path) -> None:
    """Stored before the key was configured, so nothing removed it then."""
    leaked = f"Use {KEY} and sk-{'z' * 24}"
    platform = Platform(full)
    draft = platform.campaigns.create(
        ME, name="Leak", workflow="ad-pack", brief=BriefDraft(product_name=leaked)
    )
    platform.memory.add_document(ME, kind="note", title="Leak", text=leaked)
    platform.close()
    (full.output_dir / SAVED).write_text(leaked)
    run = next(full.runs_dir.rglob("run-*.json"))
    run.write_text(run.read_text().replace("keeps drinks cold", json.dumps(leaked)[1:-1]))

    current = _settings(tmp_path / "old", api_keys=KEY)
    _backup(current, tmp_path / "all.zip")
    with zipfile.ZipFile(tmp_path / "all.zip") as archive:
        for name in archive.namelist():
            content = archive.read(name)
            assert b"0123456789" not in content.replace(b"key-0123456789abcdef", b""), name
            assert b"zzzzzzzz" not in content, name
    new = _settings(tmp_path / "new")
    restore_backup(new, tmp_path / "all.zip")
    platform = Platform(new)
    try:
        stored = platform.campaigns.view(ME, draft.id).campaign
        assert stored.brief.product_name == "Use [REDACTED] and [REDACTED]"
        assert "[REDACTED]" in platform.memory.search(ME, "leak")[0].document.text
        assert len(platform.executions(ME).runs) == 1
    finally:
        platform.close()
    with closing(sqlite3.connect(new.memory_db)) as conn, pytest.raises(sqlite3.Error):
        conn.execute("UPDATE content_versions SET note = 'x'")  # still cannot be changed


def test_deleted_data_is_not_in_a_backup(full: Settings, tmp_path: Path) -> None:
    with closing(Database(full.memory_db)) as database:
        store = CampaignStore(database)
        store.create(ME, name="Gone", workflow="ad-pack", brief=BriefDraft(goal="Zebrafish"))
        store.delete_scope(ME)
    _backup(full, tmp_path / "all.zip")
    with zipfile.ZipFile(tmp_path / "all.zip") as archive:
        assert b"Zebrafish" not in archive.read("database.db")


# --------------------------------------------------------------------------- #
# Files that are not what they should be
# --------------------------------------------------------------------------- #
def _rewrite(file: Path, change: Callable[[dict[str, bytes]], None]) -> None:
    with zipfile.ZipFile(file) as archive:
        content = {name: archive.read(name) for name in archive.namelist()}
    change(content)
    with zipfile.ZipFile(file, "w") as archive:
        for name, data in content.items():
            archive.writestr(name, data)


def _manifest(content: dict[str, bytes], **values: Any) -> None:
    content["manifest.json"] = json.dumps(
        {**json.loads(content["manifest.json"]), **values}
    ).encode()


def _add(content: dict[str, bytes], name: str, data: bytes) -> None:
    files = json.loads(content["manifest.json"])["files"]
    described = {"size": len(data), "sha256": backup.hashlib.sha256(data).hexdigest()}
    content[name] = data
    _manifest(content, files={**files, name: described})


@pytest.fixture
def damaged(full: Settings, tmp_path: Path) -> Iterator[Callable[[str], None]]:
    """Checks that a file is refused for a reason, and that nothing was changed by it."""
    file = tmp_path / "all.zip"
    _backup(full, file)
    new = _settings(tmp_path / "new")

    def refused(reason: str) -> None:
        with pytest.raises(StorageError, match=reason):
            check_backup(file)
        with pytest.raises(StorageError, match=reason):
            restore_backup(new, file)
        assert list((tmp_path / "new").rglob("*")) in ([], [new.output_dir])

    yield refused


def test_every_kind_of_damage_is_found(tmp_path: Path, damaged: Callable[[str], None]) -> None:
    file = tmp_path / "all.zip"
    good = file.read_bytes()
    for place in (200, len(good) // 2, len(good) - 30):
        file.write_bytes(good[:place] + bytes([good[place] ^ 255]) + good[place + 1 :])
        damaged("damaged")
    for part in (b"", b"no archive", good[: len(good) // 2]):
        file.write_bytes(part)
        damaged("damaged")
    for change in (
        lambda c: c.pop("database.db"),
        lambda c: c.pop("manifest.json"),
        lambda c: c.update({"extra.txt": b"x"}),
        lambda c: c.update({"database.db": c["database.db"][:-1] + b"x"}),
        lambda c: c.update({"database.db": c["database.db"] + b"x"}),
        lambda c: _manifest(c, format="1x"),
        lambda c: _add(c, "../outside.json", b"x"),
        lambda c: _add(c, "runs/../../outside.json", b"x"),
        lambda c: _add(c, "briefs/.env", b"x"),
    ):
        file.write_bytes(good)
        _rewrite(file, change)
        damaged("damaged")
    assert not (tmp_path / "outside.json").exists()


def test_a_database_that_is_none_or_is_broken_is_refused(
    tmp_path: Path, damaged: Callable[[str], None]
) -> None:
    file = tmp_path / "all.zip"
    good = file.read_bytes()
    with closing(sqlite3.connect(tmp_path / "other.db")) as conn:
        conn.execute("CREATE TABLE recipes (name)")
    for data, reason in (
        (b"SQLite format 3\0" + b"\1" * 5000, "cannot be used"),
        ((tmp_path / "other.db").read_bytes(), "no database of Campaign Forge"),
    ):
        file.write_bytes(good)
        _rewrite(file, lambda content, data=data: _add(content, "database.db", data))  # type: ignore[misc]
        damaged(reason)

    def break_a_page(content: dict[str, bytes]) -> None:
        data = bytearray(content["database.db"])
        data[8192:12288] = b"\7" * 4096
        _add(content, "database.db", bytes(data))

    file.write_bytes(good)
    _rewrite(file, break_a_page)
    damaged("damaged|cannot be used")


def test_a_backup_of_a_newer_version_is_refused(
    full: Settings, tmp_path: Path, damaged: Callable[[str], None]
) -> None:
    file = tmp_path / "all.zip"
    good = file.read_bytes()
    _rewrite(file, lambda content: _manifest(content, format=2, files="another shape"))
    damaged("newer version")
    for statement in (
        f"INSERT INTO storage_migrations VALUES ({MIGRATIONS[-1].number + 1}, 'later', 'now')",
        "INSERT INTO storage_migrations VALUES (0, 'unknown, and not the last one', 'now')",
        "UPDATE memory_meta SET value = '99' WHERE key = 'schema_version'",
    ):
        file.write_bytes(good)
        with zipfile.ZipFile(file) as archive:
            (tmp_path / "newer.db").write_bytes(archive.read("database.db"))
        with closing(sqlite3.connect(tmp_path / "newer.db")) as conn, conn:
            conn.execute(statement)
        newer = (tmp_path / "newer.db").read_bytes()
        _rewrite(file, lambda content, newer=newer: _add(content, "database.db", newer))  # type: ignore[misc]
        damaged("newer version")


def test_a_backup_of_the_released_version_can_be_used(tmp_path: Path) -> None:
    old = _settings(tmp_path / "old")
    old.memory_db.parent.mkdir(parents=True)
    released = Path(__file__).parent / "data" / "campaign_forge-2.1.7.db"
    old.memory_db.write_bytes(released.read_bytes())
    _backup(old, tmp_path / "all.zip")
    new = _settings(tmp_path / "new")
    restore_backup(new, tmp_path / "all.zip")
    with closing(SqliteMemoryStore(new.memory_db)) as memory:
        assert memory.list_brands(ME)


def test_a_backup_without_some_migrations_is_upgraded_when_it_is_opened(tmp_path: Path) -> None:
    """Such as one from a program that had number 7 before it had the numbers in between."""
    old = _settings(tmp_path / "old")
    some = tuple(migration for migration in MIGRATIONS if migration.number in (1, 7))
    values = (ME.user_id, "Summer", "email-sequence", "active", BRIEF.model_dump_json(), "[]", 1)
    with closing(Database(old.memory_db, migrations=some)) as database, database.write() as conn:
        conn.execute(
            f"INSERT INTO campaigns (id, org_id, {COLUMNS}) VALUES ('cmp-1', ?{', ?' * 9})",
            (ME.org_id, *values, "2026-12-29T10:00:00Z", "2026-12-29T10:00:00Z"),
        )
    _backup(old, tmp_path / "all.zip")
    new = _settings(tmp_path / "new")
    restore_backup(new, tmp_path / "all.zip")
    with closing(Database(new.memory_db)) as database:
        campaign = CampaignStore(database).get(ME, "cmp-1")
        assert (campaign.name, campaign.brief) == ("Summer", BRIEF)
        with database.read() as conn:
            assert applied_to(conn) == {migration.number for migration in MIGRATIONS}
    assert list(new.memory_db.parent.glob("*.bak"))


# --------------------------------------------------------------------------- #
# When something fails
# --------------------------------------------------------------------------- #
def test_a_damaged_database_is_replaced(full: Settings, tmp_path: Path) -> None:
    _backup(full, tmp_path / "all.zip")
    before = _everything(full)
    full.memory_db.write_bytes(b"not a database" * 1000)
    with pytest.raises(StorageError):
        _backup(full, tmp_path / "second.zip")
    assert not (tmp_path / "second.zip").exists()
    restored = restore_backup(full, tmp_path / "all.zip", replace=True)
    kept = {path.name.partition(".replaced-")[0]: path for path in restored.kept}
    assert set(kept) == {"campaign_forge.db", "runs"}
    assert kept["campaign_forge.db"].read_bytes().startswith(b"not a database")
    assert _everything(full) == before


def test_a_log_without_its_database_does_not_get_into_the_new_one(
    full: Settings, tmp_path: Path
) -> None:
    """What a crash leaves when somebody then deletes only the database."""
    _backup(full, tmp_path / "all.zip")
    before = _everything(full)
    log = full.memory_db.with_name(full.memory_db.name + "-wal")
    with closing(sqlite3.connect(full.memory_db)) as conn, conn:
        conn.execute("UPDATE campaigns SET name = 'From the log'")
        conn.commit()
        left = log.read_bytes()
    full.memory_db.unlink()
    log.write_bytes(left)
    restored = restore_backup(full, tmp_path / "all.zip", replace=True)
    assert _everything(full) == before
    assert any(".db-wal.replaced-" in path.name for path in restored.kept)


def test_a_restore_that_fails_halfway_changes_nothing(
    full: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _backup(full, tmp_path / "all.zip")
    before = _everything(full)
    move = backup.shutil.move

    def fails(new: Path, target: Path) -> Any:
        if target == full.runs_dir and ".backup-" in str(new):
            raise OSError(28, "No space left on device")
        return move(new, target)

    monkeypatch.setattr(backup.shutil, "move", fails)
    with pytest.raises(StorageError, match="No space left"):
        restore_backup(full, tmp_path / "all.zip", replace=True)
    monkeypatch.undo()
    assert _everything(full) == before
    assert not [path for path in full.output_dir.iterdir() if "replaced" in path.name]


def test_a_backup_overwrites_nothing_and_needs_something_to_save(
    full: Settings, tmp_path: Path
) -> None:
    (tmp_path / "mine.zip").write_text("precious")
    with pytest.raises(ConflictError, match="exists already"):
        _backup(full, tmp_path / "mine.zip")
    assert (tmp_path / "mine.zip").read_text() == "precious"
    with pytest.raises(NotFoundError, match="nothing to save"):
        _backup(_settings(tmp_path / "empty"), tmp_path / "none.zip")
    for action in (check_backup, lambda file: restore_backup(full, file)):
        with pytest.raises(NotFoundError, match="no backup"):
            action(tmp_path / "none.zip")


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #
def test_the_commands(
    full: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def use(settings: Settings) -> None:
        for name in ("memory_db", "runs_dir", "output_dir"):
            monkeypatch.setenv(f"CF_{name.upper()}", str(getattr(settings, name)))
        monkeypatch.setenv("CF_PROVIDER", "fake")
        get_settings.cache_clear()

    monkeypatch.chdir(tmp_path)
    use(full)
    assert cli_main(["backup"]) == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "the database, 2 runs, 1 saved brief." in said and "no keys" in said
    (file,) = tmp_path.glob("campaign-forge-*.zip")
    assert cli_main(["restore", str(file), "--check"]) == 0
    assert "Good:" in capsys.readouterr().out
    assert cli_main(["restore", str(file)]) == 1
    assert "Nothing was changed" in " ".join(capsys.readouterr().out.split())
    assert cli_main(["restore", str(file), "--replace"]) == 0
    assert "is kept" in capsys.readouterr().out

    use(_settings(tmp_path / "new"))
    assert cli_main(["restore", str(file), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["kept"] == []
    assert cli_main(["backup", "second.zip", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["run_files"] == 2
