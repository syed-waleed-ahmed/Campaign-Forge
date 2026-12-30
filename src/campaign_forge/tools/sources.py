"""Loading user-supplied sources (files and URLs) and turning them into evidence.

The command line and the dashboard read files with the same function,
:func:`source_document`. A document longer than the limit is shortened, and its
``cut`` field says how much was used, so nobody takes a part for the whole.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

from ..domain.provenance import Evidence
from ..domain.sources import MAX_SOURCE_CHARS, SourceBundle, SourceDocument, trim
from ..domain.tables import notation_examples, read_table, table_line
from ..exceptions import ConfigurationError, ToolError
from ..loaders import decode_text, json_text
from .fetch import PageReader, SafeFetcher

MAX_FILE_BYTES = 1_000_000
#: What an evidence record keeps of a document when no step says what it read of it.
_MAX_EXCERPT = 8000
_TEXT_SUFFIXES = {".txt", ".md", ".markdown"}


def text_document(
    name: str, text: str, origin: str = "user", notation: tuple[tuple[int, str], ...] = ()
) -> SourceDocument:
    """A source document from plain text, shortened to the limit if necessary."""
    text = trim(text)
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
    header = table_line(rows[0], separator) if rows else ""
    # A longer header is not used as a table, and csv can refuse it in the wrong reading.
    if 0 < len(header) <= MAX_SOURCE_CHARS + 1 and read_table(header)[0] != separator:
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
    raw = json_text(data, name) if suffix == ".json" else decode_text(data)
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


def load_source_url(url: str, fetcher: PageReader) -> SourceDocument:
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


def bundle_evidence(bundle: SourceBundle, read: Sequence[str] | None = None) -> list[Evidence]:
    """Evidence records for every document in a bundle (deterministic ids).

    ``read`` is what a step read of each document, with its note where the text is cut. A
    record keeps that and no more, so whoever looks a finding up sees the words that the model
    had. Without it, a record keeps the document from its start.
    """
    texts = [_excerpt(doc.content) for doc in bundle.documents] if read is None else read
    return [
        Evidence.create(source=doc.source, title=doc.heading, excerpt=text)
        for doc, text in zip(bundle.documents, texts, strict=True)
    ]


def _excerpt(text: str) -> str:
    if len(text) <= _MAX_EXCERPT:
        return text
    kept = _MAX_EXCERPT - 100
    return f"{text[:kept]}\n[cut here: the first {kept:,} of {len(text):,} characters]"
