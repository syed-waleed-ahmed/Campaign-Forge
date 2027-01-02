# ADR-042: Numbered migrations, with a copy of the file first

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Tables that are created with `CREATE TABLE IF NOT EXISTS` cannot be changed later, and people have files
with data from version 2.1.

## Decision

- Migrations have numbers, and the file lists the ones that it has had. All missing ones run in one
  transaction, so a file has the old format or the new one.
- Before the first migration of a file with content, SQLite's own backup writes a copy beside it:
  `<file>.v<number>-<time>.bak`.
- A file with a migration that the program does not know is refused with a message.
- Tests upgrade a file that a released version wrote, and check that a migration that fails leaves the
  file as it was.

## Consequences

- A version from 2.2 on refuses a file that a newer one has upgraded. It can open the copy.
- The program does not delete the copies. They hold the same data as the file, so they have to be deleted
  by hand with it ([security](../SECURITY.md#deleting-for-good)).
