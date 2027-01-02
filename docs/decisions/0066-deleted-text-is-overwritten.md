# ADR-066: Deleted text is overwritten at once

- **Status:** accepted
- **Date:** 2026-12-29

## Context

SQLite marks the space of a deleted row as free and leaves the text in it. The log beside the file keeps
old pages, and the search index only marks deleted words. Writing the whole file again after each
deletion is too slow, and fails while another program uses the file.

## Decision

- Every connection sets `PRAGMA secure_delete=ON`, so what is deleted or replaced is overwritten with
  zeros.
- A deletion ends with a checkpoint that empties the log. If another program prevents that, the deletion
  still counts, and the server logs what is left.
- After a deletion the search index is merged.
- `campaign-forge memory forget` still writes the file again, for what earlier versions left there.

## Consequences

- Measured on 2026-12-29, the speed of the server did not change by more than two runs of the same code
  differ. Deleting one campaign of 1,000 takes 15 ms instead of 4.
- Runs in files of their own are deleted and not overwritten. On an SSD, overwriting would promise more
  than it does.
- The copies before a migration ([ADR-042](0042-numbered-migrations.md)) and backups are not touched.
  [Security](../SECURITY.md#deleting-for-good) lists what a person has to delete by hand.

## Alternatives

- *The option `secure-delete` of the search index.* It is about four times faster, but SQLite before 3.42
  cannot read an index that used it, and a backup can move to such a computer.
