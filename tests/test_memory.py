"""The SQLite memory store: tenant isolation, deletion, secret redaction and search.

Every behavioural test runs twice: with FTS5 (BM25 ranking) and with the LIKE
fallback, so both search paths keep the same contract.
"""

from __future__ import annotations

import shutil
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from campaign_forge.domain import BrandProfile, Scope
from campaign_forge.exceptions import ConflictError, MemoryNotFoundError, MemoryStoreError
from campaign_forge.memory import IN_MEMORY, SqliteMemoryStore, connect, fts5_available
from campaign_forge.memory import sqlite as memory_sqlite
from campaign_forge.memory.sqlite import query_tokens
from campaign_forge.security import REDACTED

ALICE = Scope(org_id="acme", user_id="alice")
BOB = Scope(org_id="acme", user_id="bob")
OTHER_ORG = Scope(org_id="globex", user_id="alice")
#: Who has the computer. The brand of the file below is theirs.
ME = Scope.local()
CONFIGURED_SECRET = "configured-secret-value-123"
#: Written by the released version 2.1.7. Its brands do not say who changed them.
FILE_2_1_7 = Path(__file__).parent / "data" / "campaign_forge-2.1.7.db"


def _brand(name: str = "EcoSip", **fields: object) -> BrandProfile:
    values: dict[str, object] = {
        "name": name,
        "voice": "Plain and warm.",
        "banned_terms": ["cheap"],
        "preferred_terms": ["for years"],
    }
    values.update(fields)
    return BrandProfile.model_validate(values)


@pytest.fixture(params=[True, False], ids=["fts5", "like"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[SqliteMemoryStore]:
    memory = SqliteMemoryStore(
        tmp_path / "memory.db", use_fts=request.param, secrets=[CONFIGURED_SECRET]
    )
    if request.param and not memory.full_text:
        memory.close()
        pytest.skip("this SQLite build has no FTS5")
    assert memory.full_text is request.param
    yield memory
    memory.close()


def _all_rows(path: Path) -> str:
    """Every value in every table (FTS shadow tables included), as one string."""
    conn = connect(path)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        return "\n".join(
            str(tuple(row)) for table in tables for row in conn.execute(f'SELECT * FROM "{table}"')
        )
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Brands
# --------------------------------------------------------------------------- #
def test_brands_are_scoped_replaced_and_deleted(store: SqliteMemoryStore) -> None:
    store.save_brand(ALICE, _brand())
    assert store.get_brand(ALICE, "  ECOSIP ").name == "EcoSip"  # looked up by slug
    with pytest.raises(MemoryNotFoundError):
        store.get_brand(BOB, "EcoSip")
    assert store.list_brands(OTHER_ORG) == []

    store.save_brand(ALICE, _brand(voice="Bold and bright."))
    brands = store.list_brands(ALICE)
    assert [b.voice for b in brands] == ["Bold and bright."]  # same name replaces

    store.save_brand(ALICE, _brand("Aqua"))
    assert [b.name for b in store.list_brands(ALICE)] == ["Aqua", "EcoSip"]
    store.delete_brand(ALICE, "EcoSip")
    with pytest.raises(MemoryNotFoundError):
        store.delete_brand(ALICE, "EcoSip")


def test_similar_names_never_overwrite_each_other(store: SqliteMemoryStore) -> None:
    for name in ("M\u00fcller", "M\u00f6ller", "C++", "C#", "C"):
        store.save_brand(ALICE, _brand(name, voice=f"The voice of {name}."))
    assert len(store.list_brands(ALICE)) == 5
    for name in ("M\u00fcller", "M\u00f6ller", "C++", "C#", "C"):
        assert store.get_brand(ALICE, name).voice == f"The voice of {name}."
    store.delete_brand(ALICE, "C#")
    assert [b.name for b in store.list_brands(ALICE)] == ["C", "C++", "M\u00f6ller", "M\u00fcller"]


def test_brands_stored_by_an_older_version_are_still_found(store: SqliteMemoryStore) -> None:
    store.save_brand(ALICE, _brand("C++", voice="Old voice."))
    with store._tx() as conn:  # the key that versions up to 2.1.3 wrote
        conn.execute("UPDATE brands SET slug = 'c'")
    assert store.get_brand(ALICE, "c++").voice == "Old voice."
    store.save_brand(ALICE, _brand("C++", voice="New voice."))
    store.save_brand(ALICE, _brand("C", voice="Another brand."))
    assert [(b.name, b.voice) for b in store.list_brands(ALICE)] == [
        ("C", "Another brand."),
        ("C++", "New voice."),
    ]
    store.delete_brand(ALICE, "C++")
    assert [b.name for b in store.list_brands(ALICE)] == ["C"]


def _older_brands(store: SqliteMemoryStore, *stored: tuple[str, str]) -> None:
    """Brands (key, name) as earlier versions stored them."""
    for number, (slug, name) in enumerate(stored):
        store.save_brand(ALICE, _brand(f"Placeholder {number}", voice=f"The voice of {slug}."))
        with store._tx() as conn:
            conn.execute(
                "UPDATE brands SET slug = ?, name = ?, "
                "profile_json = json_set(profile_json, '$.name', ?) WHERE slug = ?",
                (slug, name, name, f"placeholder-{number}"),
            )


def test_older_brands_whose_names_look_the_same_stay_apart(
    store: SqliteMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    composed, decomposed = "M\u00fcller", "Mu\u0308ller"  # one letter, or u and two dots
    _older_brands(store, ("m-ller", composed), ("mu-ller", decomposed))
    assert store.get_brand(ALICE, composed).voice == "The voice of m-ller."
    assert store.get_brand(ALICE, decomposed).voice == "The voice of mu-ller."
    monkeypatch.setattr(memory_sqlite, "MAX_BRANDS_PER_SCOPE", 2)
    with pytest.raises(MemoryStoreError, match="already stores 2 brands"):
        store.save_brand(ALICE, _brand("Aqua"))
    store.delete_brand(ALICE, decomposed)
    assert [b.voice for b in store.list_brands(ALICE)] == ["The voice of m-ller."]


def test_a_new_brand_never_takes_a_key_in_use(store: SqliteMemoryStore) -> None:
    _older_brands(store, ("c", "C++"))
    store.save_brand(ALICE, _brand("C-2e7d2c03"))  # the key "C" would fall back to
    store.save_brand(ALICE, _brand("C"))
    assert [b.name for b in store.list_brands(ALICE)] == ["C", "C++", "C-2e7d2c03"]


def test_brand_limit_and_unstorable_profiles(
    store: SqliteMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(memory_sqlite, "MAX_BRANDS_PER_SCOPE", 1)
    store.save_brand(ALICE, _brand())
    store.save_brand(ALICE, _brand(voice="Updated."))  # replacing is allowed at the limit
    with pytest.raises(MemoryStoreError, match="limit"):
        store.save_brand(ALICE, _brand("Aqua"))
    # Two different secrets both redact to the same marker, so the terms would clash.
    clash = _brand("Leaky", preferred_terms=["gsk_" + "a" * 20], banned_terms=["sk-" + "b" * 20])
    with pytest.raises(MemoryStoreError, match="cannot be stored"):
        store.save_brand(BOB, clash)


# --------------------------------------------------------------------------- #
# Isolation and deletion
# --------------------------------------------------------------------------- #
def test_documents_never_cross_scopes(store: SqliteMemoryStore) -> None:
    doc = store.add_document(ALICE, "campaign", "Summer bottle launch", "EcoSip bottle summer push")
    assert [h.document.id for h in store.search(ALICE, "bottle")] == [doc.id]
    for other in (BOB, OTHER_ORG):
        assert store.search(other, "bottle") == []
        assert store.list_documents(other) == []
        with pytest.raises(MemoryNotFoundError):
            store.get_document(other, doc.id)
        with pytest.raises(MemoryNotFoundError):
            store.delete_document(other, doc.id)
    assert store.get_document(ALICE, doc.id) == doc


def test_delete_scope_removes_everything_in_that_scope_only(store: SqliteMemoryStore) -> None:
    store.save_brand(ALICE, _brand())
    store.add_document(ALICE, "campaign", "Bottle launch", "bottle campaign")
    store.add_document(ALICE, "note", "Bottle idea", "bottle note")
    kept = store.add_document(BOB, "note", "Bob's bottle", "bottle note")

    assert store.counts(ALICE) == {"brands": 1, "campaign": 1, "note": 1}
    assert store.delete_scope(ALICE) == 3
    assert store.counts(ALICE) == {"brands": 0, "campaign": 0, "note": 0}
    assert store.search(ALICE, "bottle") == []
    assert store.list_brands(ALICE) == []
    assert [h.document.id for h in store.search(BOB, "bottle")] == [kept.id]
    assert store.delete_scope(ALICE) == 0


def test_documents_are_listed_newest_first_and_deleted(store: SqliteMemoryStore) -> None:
    first = store.add_document(ALICE, "note", "First", "one")
    second = store.add_document(ALICE, "campaign", "Second", "two")
    third = store.add_document(ALICE, "note", "Third", "three")
    assert [d.id for d in store.list_documents(ALICE)] == [third.id, second.id, first.id]
    assert [d.id for d in store.list_documents(ALICE, kind="note", limit=1)] == [third.id]
    store.delete_document(ALICE, third.id)
    assert [d.id for d in store.list_documents(ALICE, kind="note")] == [first.id]
    with pytest.raises(MemoryNotFoundError):
        store.get_document(ALICE, "not-an-id")


def test_a_ref_identifies_one_document(store: SqliteMemoryStore) -> None:
    store.add_document(ALICE, "campaign", "Old title", "draft wording", ref="run-1")
    newer = store.add_document(ALICE, "campaign", "New title", "final wording", ref="run-1")
    assert [d.id for d in store.list_documents(ALICE)] == [newer.id]
    assert store.search(ALICE, "draft") == []
    assert [h.document.title for h in store.search(ALICE, "final")] == ["New title"]


def test_document_limits_and_validation(
    store: SqliteMemoryStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(memory_sqlite, "MAX_DOCUMENTS_PER_SCOPE", 2)
    store.add_document(ALICE, "note", "One", "1", ref="a")
    store.add_document(ALICE, "note", "Two", "2")
    store.add_document(ALICE, "note", "One again", "1b", ref="a")  # a replacement fits
    with pytest.raises(MemoryStoreError, match="limit"):
        store.add_document(ALICE, "note", "Three", "3")
    with pytest.raises(MemoryStoreError, match="text"):
        store.add_document(BOB, "note", "Huge", "x" * 20_001)
    with pytest.raises(MemoryStoreError, match="kind"):
        store.add_document(BOB, "diary", "Bad kind", "x")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #
def test_secrets_never_reach_storage(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    leaked = ["gsk_" + "Q" * 24, "sk-" + "w" * 24, CONFIGURED_SECRET]
    with SqliteMemoryStore(path, secrets=[CONFIGURED_SECRET]) as memory:
        doc = memory.add_document(
            ALICE,
            "note",
            f"Key {leaked[0]}",
            f"Use {leaked[1]} and {leaked[2]} to log in.",
            metadata={"hint": leaked[0], "count": 3},
        )
        memory.save_brand(ALICE, _brand(voice=f"Never say {CONFIGURED_SECRET}."))
        assert REDACTED in doc.title and REDACTED in doc.text
        assert doc.metadata == {"hint": REDACTED, "count": 3}
        assert memory.search(ALICE, "log")[0].document.text.count(REDACTED) == 2
    stored = _all_rows(path)
    assert "log in" in stored  # the content itself was written...
    for secret in leaked:
        assert secret not in stored  # ...but no secret, in any table or index


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #
def test_search_ranks_documents_matching_more_terms_first(store: SqliteMemoryStore) -> None:
    both = store.add_document(ALICE, "campaign", "Summer bottle launch", "hydration bottle push")
    one = store.add_document(ALICE, "note", "Bottle notes", "an idea about a bottle")
    store.add_document(ALICE, "note", "Winter coat", "a warm coat")
    hits = store.search(ALICE, "hydration bottle")
    assert [h.document.id for h in hits] == [both.id, one.id]
    assert hits[0].score > hits[1].score
    assert [h.document.id for h in store.search(ALICE, "bottle", kinds=("note",))] == [one.id]
    assert len(store.search(ALICE, "bottle", limit=1)) == 1
    assert store.search(ALICE, "bottle", kinds=()) == []


def test_search_queries_cannot_inject_syntax(store: SqliteMemoryStore) -> None:
    store.add_document(ALICE, "note", "Snake case", "snake_case naming, abc letters")
    hostile = 'bottle" OR * NEAR( -- ; DROP TABLE documents; %'
    assert store.search(ALICE, hostile) == []  # reduced to plain words; nothing matches
    assert len(store.search(ALICE, "snake_case")) == 1
    assert store.search(ALICE, "a_c") == []  # "_" is literal, never a LIKE wildcard
    assert store.search(ALICE, "%") == []
    assert store.list_documents(ALICE)  # the table is intact


def test_query_tokens() -> None:
    assert query_tokens("A b, Bottle bottle!! x2") == ["bottle", "x2"]
    assert query_tokens("") == []
    assert len(query_tokens(" ".join(f"word{i}" for i in range(30)))) == 12


# --------------------------------------------------------------------------- #
# Files, schema and the FTS fallback
# --------------------------------------------------------------------------- #
def test_index_is_rebuilt_after_writes_without_fts(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    with SqliteMemoryStore(path) as first:
        if not first.full_text:
            pytest.skip("this SQLite build has no FTS5")
        old = first.add_document(ALICE, "note", "Alpha", "alpha content")
    with SqliteMemoryStore(path, use_fts=False) as fallback:
        fallback.add_document(ALICE, "note", "Beta", "beta content")
        fallback.delete_document(ALICE, old.id)
    with SqliteMemoryStore(path) as reopened:
        assert reopened.full_text
        assert [h.document.title for h in reopened.search(ALICE, "beta")] == ["Beta"]
        assert reopened.search(ALICE, "alpha") == []
        conn = connect(path)
        try:
            stale = conn.execute("SELECT value FROM memory_meta WHERE key='fts_stale'").fetchall()
        finally:
            conn.close()
        assert stale == []


def test_newer_schema_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "memory.db"
    SqliteMemoryStore(path).close()
    conn = sqlite3.connect(path)
    with conn:
        conn.execute("UPDATE memory_meta SET value = '99' WHERE key = 'schema_version'")
    conn.close()
    with pytest.raises(MemoryStoreError, match="schema 99"):
        SqliteMemoryStore(path)


# --------------------------------------------------------------------------- #
# Who changed a brand
# --------------------------------------------------------------------------- #
@pytest.fixture
def old_file(tmp_path: Path) -> Path:
    return Path(shutil.copy(FILE_2_1_7, tmp_path / "memory.db"))


def _brand_columns(path: Path) -> list[str]:
    conn = sqlite3.connect(path)
    try:
        return [row[1] for row in conn.execute("PRAGMA table_info(brands)")]
    finally:
        conn.close()


def test_a_change_that_comes_second_hears_who_was_first(store: SqliteMemoryStore) -> None:
    bea, bob = (
        Scope(org_id=scope.org_id, user_id=scope.user_id, person=name)
        for scope, name in ((ALICE, "Bea"), (BOB, "Bob"))
    )
    brand = store.create_brand(ALICE, _brand())
    opened = brand.profile.fingerprint()

    def late() -> str:
        with pytest.raises(ConflictError) as error:
            store.change_brand(ALICE, brand.id, _brand(voice="Dry."), base=opened)
        return str(error.value)

    store.change_brand(bea, brand.id, _brand(voice="Warm."), base=opened)
    assert late() == "The brand was changed by Bea after you opened it. Your change was not saved."
    # Saving it by its name is a change by nobody with a name, and not by Bea any more.
    store.save_brand(ALICE, _brand(voice="Plain."))
    nameless = "The brand was changed after you opened it. Your change was not saved."
    assert late() == nameless
    # The same words again are no change, so they are nobody's.
    plain = _brand(voice="Plain.")
    store.change_brand(bea, brand.id, plain, base=plain.fingerprint())
    assert late() == nameless
    # Somebody else has a brand with this key, and it says nothing here.
    store.create_brand(bob, _brand())
    store.change_brand(bob, brand.id, _brand(voice="Loud."), base=opened)
    assert late() == nameless


def test_a_file_of_an_older_version_learns_who_changed_a_brand(old_file: Path) -> None:
    before = _brand_columns(old_file)
    bea = Scope(org_id=ME.org_id, user_id=ME.user_id, person="Bea")
    with SqliteMemoryStore(old_file) as memory:
        (brand,) = memory.stored_brands(ME)
        opened = brand.profile.fingerprint()
        assert brand.profile.voice == "plain and practical"
        with pytest.raises(ConflictError, match="The brand was changed after you opened it"):
            memory.change_brand(ME, brand.id, _brand(), base="another one")
        memory.change_brand(bea, brand.id, _brand(), base=opened)
        with pytest.raises(ConflictError, match="The brand was changed by Bea after you opened"):
            memory.change_brand(ME, brand.id, _brand(voice="Dry."), base=opened)
    assert _brand_columns(old_file) == [*before, "changed_by", "changed_at"]
    with SqliteMemoryStore(old_file) as again:  # nothing is left to do
        assert again.get_brand(ME, "EcoSip") == _brand()
    assert _brand_columns(old_file) == [*before, "changed_by", "changed_at"]


def test_a_change_by_an_older_version_of_the_program_is_nobodys(old_file: Path) -> None:
    bea = Scope(org_id=ME.org_id, user_id=ME.user_id, person="Bea")
    with SqliteMemoryStore(old_file) as memory:
        (brand,) = memory.stored_brands(ME)
        opened = brand.profile.fingerprint()
        memory.change_brand(bea, brand.id, _brand(voice="Warm."), base=opened)
        # An older version knows neither column: it replaces the profile and the time.
        older = sqlite3.connect(old_file)
        with older:
            older.execute(
                "UPDATE brands SET profile_json = ?, updated_at = ? WHERE slug = ?",
                (
                    _brand(voice="Plain.").model_dump_json(exclude_defaults=True),
                    "2027-01-05T10:15:00+00:00",
                    brand.id,
                ),
            )
        older.close()
        with pytest.raises(ConflictError) as error:
            memory.change_brand(ME, brand.id, _brand(voice="Dry."), base=opened)
    nameless = "The brand was changed after you opened it. Your change was not saved."
    assert str(error.value) == nameless


def test_programs_that_open_an_older_file_together_add_the_column_once(old_file: Path) -> None:
    problems: list[Exception] = []
    start = threading.Barrier(4)

    def open_it() -> None:
        start.wait()
        try:
            SqliteMemoryStore(old_file).close()
        except Exception as exc:
            problems.append(exc)

    threads = [threading.Thread(target=open_it) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert problems == []
    columns = _brand_columns(old_file)
    assert (columns.count("changed_by"), columns.count("changed_at")) == (1, 1)


def test_an_older_file_with_a_newer_schema_is_refused_as_it_is(old_file: Path) -> None:
    conn = sqlite3.connect(old_file)
    with conn:
        conn.execute("UPDATE memory_meta SET value = '99' WHERE key = 'schema_version'")
    conn.close()
    before = _brand_columns(old_file)
    with pytest.raises(MemoryStoreError, match="schema 99"):
        SqliteMemoryStore(old_file)
    assert _brand_columns(old_file) == before


def test_in_memory_store_lives_only_as_long_as_the_object() -> None:
    with SqliteMemoryStore(IN_MEMORY) as memory:
        memory.add_document(ALICE, "note", "Temp", "temporary")
        assert len(memory.search(ALICE, "temporary")) == 1
    with SqliteMemoryStore() as fresh:
        assert fresh.search(ALICE, "temporary") == []
    conn = connect(IN_MEMORY)
    assert isinstance(fts5_available(conn), bool)
    conn.close()
