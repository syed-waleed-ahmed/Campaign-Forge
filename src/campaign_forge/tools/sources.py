"""Loading user-supplied sources (files and URLs) and turning them into evidence.

The command line and the dashboard read files with the same function,
:func:`source_document`. A document longer than the limit is shortened, and its
``cut`` field says how much was used, so nobody takes a part for the whole.
"""

from __future__ import annotations

import codecs
import json
from collections.abc import Iterable
from pathlib import Path

from ..domain.provenance import Evidence
from ..domain.sources import MAX_SOURCE_CHARS, SourceBundle, SourceDocument
from ..domain.tables import notation_examples, read_table, table_line
from ..exceptions import ConfigurationError, ToolError
from .fetch import SafeFetcher

MAX_FILE_BYTES = 1_000_000
_TEXT_SUFFIXES = {".txt", ".md", ".markdown"}


def decode_text(data: bytes) -> str:
    """Text as editors and Excel save it: UTF-8 (with or without a mark), UTF-16 or Windows."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def text_document(
    name: str, text: str, origin: str = "user", notation: tuple[tuple[int, str], ...] = ()
) -> SourceDocument:
    """A source document from plain text, shortened to the limit if necessary."""
    text = text.strip()
    cut = ""
    if len(text) > MAX_SOURCE_CHARS:
        cut = f"first {MAX_SOURCE_CHARS:,} of {len(text):,} characters"
        text = text[: MAX_SOURCE_CHARS - 3] + "..."
    return SourceDocument(name=name[:300], content=text, origin=origin, cut=cut, notation=notation)


def _csv_document(name: str, raw: str, origin: str) -> SourceDocument:
    """The table with its quotes kept, cut after a whole row if it is too long.

    The rows left out can be the only ones that show how the file writes numbers, so
    examples of them go along.
    """
    separator, rows = read_table(raw)
    sep_line = ""
    if rows and read_table(table_line(rows[0], separator))[0] != separator:
        sep_line = f"sep={separator}\n"  # only the file's own "sep=" line said so
    kept: list[str] = []
    size = len(sep_line) - 1  # the document does not keep the last line break
    for row in rows:
        line = table_line(row, separator)
        size += len(line)
        if size > MAX_SOURCE_CHARS:
            break
        kept.append(line)
    if not kept:  # the header alone is over the limit
        return text_document(name, raw, origin)
    notation = notation_examples(rows[len(kept) :], columns=len(rows[0]))
    if len(kept) < 2 <= len(rows):  # the first row alone is
        return text_document(name, raw, origin, notation)
    data_rows = len(rows) - 1
    cut = "" if len(kept) == len(rows) else f"first {len(kept) - 1:,} of {data_rows:,} rows"
    content = sep_line + "".join(kept)
    return SourceDocument(
        name=name[:300], content=content, origin=origin, cut=cut, notation=notation
    )


def source_document(name: str, data: bytes, origin: str = "user") -> SourceDocument:
    """A source document from the bytes of a ``.txt``, ``.md``, ``.csv`` or ``.json`` file.

    Raises:
        ConfigurationError: if the file is empty, too large, or cannot be read as its type.
    """
    suffix = Path(name).suffix.lower()
    if suffix not in _TEXT_SUFFIXES | {".csv", ".json"}:
        raise ConfigurationError(
            f"{name}: unsupported source type {suffix!r} (txt, md, csv, json)."
        )
    if len(data) > MAX_FILE_BYTES:
        raise ConfigurationError(f"{name} is larger than {MAX_FILE_BYTES} bytes.")
    raw = decode_text(data)
    if not raw.strip():
        raise ConfigurationError(f"{name} is empty.")
    if suffix == ".csv":
        try:
            return _csv_document(name, raw, origin)
        except ValueError as exc:
            raise ConfigurationError(f"{name}: {exc}") from exc
    if suffix == ".json":
        try:
            raw = json.dumps(json.loads(raw), ensure_ascii=False, indent=1)
        except (ValueError, RecursionError) as exc:  # also nested too deeply, or a huge number
            raise ConfigurationError(f"{name} is not valid JSON: {exc}") from exc
    return text_document(name, raw, origin)


def load_source_file(path: Path) -> SourceDocument:
    """A source document from a ``.txt``, ``.md``, ``.csv`` or ``.json`` file on disk.

    Raises:
        ConfigurationError: if the file is missing, too large, or an unsupported type.
    """
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ConfigurationError(f"{path} is larger than {MAX_FILE_BYTES} bytes.")
        data = path.read_bytes()
    except OSError as exc:
        raise ConfigurationError(f"Cannot read source {path}: {exc}") from exc
    return source_document(path.name, data, origin=f"file:{path.name}")


def load_source_url(url: str, fetcher: SafeFetcher) -> SourceDocument:
    """A source document from a user-supplied URL (fetched with every guard on).

    Raises:
        ConfigurationError: wrapping the tool error, so the CLI reports it as user input.
    """
    try:
        final_url, title, text = fetcher.fetch_text(url)
    except ToolError as exc:
        raise ConfigurationError(f"Source {url}: {exc}") from exc
    return text_document(title, text, origin=final_url)


def load_sources(items: Iterable[str], fetcher: SafeFetcher | None = None) -> SourceBundle:
    """Build a bundle from a mix of file paths and http(s) URLs."""
    documents: list[SourceDocument] = []
    for item in items:
        if item.startswith(("http://", "https://")):
            documents.append(load_source_url(item, fetcher or SafeFetcher()))
        else:
            documents.append(load_source_file(Path(item)))
    return SourceBundle(documents=tuple(documents))


def bundle_evidence(bundle: SourceBundle) -> list[Evidence]:
    """Evidence records for every document in a bundle (deterministic ids)."""
    return [
        Evidence.create(
            source=doc.origin if doc.origin.startswith("http") else f"user:{doc.name}",
            title=doc.name,
            excerpt=doc.content[:8000],
        )
        for doc in bundle.documents
    ]
