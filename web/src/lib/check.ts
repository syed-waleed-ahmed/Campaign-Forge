import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { type Content, type KeyMessage, type Note, api, isSignedOut } from "../api/client";
import { keys } from "../api/queries";
import type { Problems } from "./limits";
import { type Data, at, same } from "./places";
import { steady } from "./steady";

/** How long nobody types before the text is checked. */
const PAUSE_MS = 600;

/** What the server said about a text, and the text it was about. */
interface Answer {
  version: number;
  data: Data;
  notes: Note[];
  problems: Problems;
  messages: KeyMessage[];
}

export interface Check {
  notes: Note[];
  /** Where the key messages of the brief stand in the text. */
  messages: KeyMessage[];
  problems: Problems;
  /** Why the last change could not be checked. */
  failed: string | null;
  /** The server refused to save `data`. */
  refuse: (data: Data, problems: Problems) => void;
}

/**
 * The notes and the problems of a text while it is edited. The server finds them, a moment after
 * the last change. An answer about an older text is thrown away if a newer one is on its way. What
 * is on the page meanwhile is the part of the last answer that is still true. For the key
 * messages it is the whole last answer.
 */
export function useCheck(
  campaign: string,
  saved: Content | undefined,
  draft: Data | null,
  onNew: (notes: Note[]) => void,
): Check {
  const client = useQueryClient();
  const [last, setLast] = useState<Answer | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const version = saved?.version.number ?? 0;
  const item = saved?.id ?? "";

  const accepted = saved?.accepted;
  // Words that were marked as right while the text is edited. The note on them goes at once, and
  // the server is asked again, because it finds the same value in other words too.
  const marked = (note: Note) =>
    note.can_accept && accepted?.some(({ quote }) => quote === note.quote);

  const answer = last?.version === version ? last : null;
  const known = answer?.notes ?? saved?.notes ?? [];
  const notes = draft
    ? known.filter((note) => holds(note, draft) && !marked(note))
    : (saved?.notes ?? []);
  const problems = draft && answer ? stillWrong(answer, draft) : {};
  const messages = (draft && answer?.messages) || (saved?.key_messages ?? []);

  const latest = useRef({ notes, onNew });
  useEffect(() => {
    latest.current = { notes, onNew };
  });
  useEffect(() => {
    if (!draft) return;
    const abort = new AbortController();
    const timer = window.setTimeout(() => {
      api.check(campaign, item, draft, abort.signal).then(
        (found) => {
          if (abort.signal.aborted) return;
          const before = latest.current.notes;
          steady(() => {
            setFailed(null);
            setLast({
              version,
              data: draft,
              notes: found.notes,
              problems: Object.fromEntries(found.problems.map((p) => [p.path, p.message])),
              messages: found.key_messages,
            });
          });
          const isNew = (note: Note) =>
            !before.some((other) => other.path === note.path && other.quote === note.quote);
          if (found.notes.some(isNew)) latest.current.onNew(found.notes.filter(isNew));
        },
        (error: unknown) => {
          if (abort.signal.aborted) return;
          if (isSignedOut(error)) void client.invalidateQueries({ queryKey: keys.session });
          setFailed(error instanceof Error ? error.message : String(error));
        },
      );
    }, PAUSE_MS);
    return () => {
      window.clearTimeout(timer);
      abort.abort();
    };
  }, [campaign, item, version, draft, accepted, client]);

  return {
    notes,
    messages,
    problems,
    failed: draft ? failed : null,
    refuse: (data, found) => setLast({ version, data, notes, messages, problems: found }),
  };
}

/** A note is about words. As long as they are in the field, it is true. */
export function holds(note: Note, data: Data): boolean {
  const text = at(data, note.path);
  return typeof text === "string" && text.includes(note.quote);
}

/** The problems of fields that nobody has changed since. */
function stillWrong(answer: Answer, data: Data): Problems {
  return Object.fromEntries(
    Object.entries(answer.problems).filter(([place]) =>
      place ? same(at(data, place), at(answer.data, place)) : data === answer.data,
    ),
  );
}
