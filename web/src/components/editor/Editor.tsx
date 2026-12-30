import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  ApiError,
  type Campaign,
  type Content,
  type ContentSummary,
  api,
  isConflict,
} from "../../api/client";
import { keys, useVersions } from "../../api/queries";
import type { Check } from "../../lib/check";
import { type Part, placeLabel } from "../../lib/forms";
import { BLANK, findProblems, readProblems } from "../../lib/limits";
import { type Data, followed, listAt, put, same } from "../../lib/places";
import { count } from "../../lib/text";
import { Confirm, Field, Notice, focusProblem } from "../ui";
import "./editor.css";
import { Form, type Removed, focusFirst, focusOn, placeOf } from "./form";
import { Parts } from "./lists";

const NOTE_LIMIT = 500;

/** A changed text that is not saved yet, and the version it started from. */
export interface Draft {
  base: number;
  data: Data;
}

/** The newest version of a text as a form, and what is needed to save it as the next one. */
export function Editor({
  campaign,
  item,
  parts,
  saved,
  draft,
  setDraft,
  check,
  store,
  tell,
}: {
  campaign: Campaign;
  item: ContentSummary;
  parts: Part[];
  saved: Content;
  draft: Draft | null;
  setDraft: (draft: Draft | null | ((current: Draft | null) => Draft | null)) => void;
  check: Check;
  store: (content: Content) => void;
  tell: (news: string) => void;
}) {
  const client = useQueryClient();
  const form = useRef<HTMLFormElement>(null);
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const [removed, setRemoved] = useState<Removed | null>(null);
  const [order, setOrder] = useState(0);
  const [dropping, setDropping] = useState(false);
  const data = draft?.data ?? saved.data;
  const newest = item.version;
  const outrun = draft !== null && draft.base < newest;
  const versions = useVersions(campaign.id, item.id, newest).data ?? [];
  const other = versions.find(({ number }) => number === newest)?.saved_by;
  const found = draft ? findProblems(draft.data, saved.limits) : {};
  const problems = { ...check.problems, ...found };

  const start = () => {
    setTried(false);
    setRemoved(null);
  };
  /** The last place in the text that had the focus. */
  const last = useRef("");
  /** Where the focus goes when the bar with the buttons is gone: back to the text. */
  const next = useRef<{ place: string; moved: boolean } | null>(null);
  useEffect(() => {
    if (next.current) focusOn(next.current.place, { preventScroll: !next.current.moved });
    next.current = null;
  });
  const save = useMutation({
    mutationFn: ({ base, data }: Draft) =>
      api.edit(campaign.id, item.id, { base_version: base, data, note: note.trim() }),
    onSuccess: (content, sent) => {
      const place = draft?.data === sent.data ? placeAfter(last.current, sent, content) : last.current;
      next.current = { place, moved: place !== last.current };
      store(content);
      tell(`Saved as version ${content.version.number}.`);
      setNote("");
      start();
      // What was typed while the request was on its way is a change to the new version.
      setDraft((current) =>
        current && current.data !== sent.data
          ? { base: content.version.number, data: current.data }
          : null,
      );
    },
    onError: (error, sent) => {
      if (isConflict(error)) {
        void client.invalidateQueries({ queryKey: keys.campaign(campaign.id) });
      } else if (error instanceof ApiError) {
        check.refuse(sent.data, readProblems(error.details));
      }
    },
  });
  useEffect(() => {
    if (save.isError) focusProblem(form.current);
  }, [save.isError]);

  const submit = (base: number) => {
    if (!draft || save.isPending) return;
    const places = Object.keys(found);
    if (places.length > 0) {
      setTried(true);
      focusFirst(places);
    } else if (note.length > NOTE_LIMIT) {
      focusProblem(form.current);
    } else {
      save.mutate({ base, data: draft.data });
    }
  };
  const shortcut = (event: KeyboardEvent) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      if (!outrun) submit(newest);
    }
  };
  const write = (place: string, value: unknown) => {
    tell("");
    const next = put(data, place, value);
    // The version on the page: a newer one may be known already, but not loaded yet.
    const base = draft?.base ?? saved.version.number;
    setDraft(base === newest && same(next, saved.data) ? null : { base, data: next });
  };
  const drop = () => {
    setDropping(false);
    setDraft(null);
    setOrder((current) => current + 1);
    start();
    save.reset();
    next.current = { place: last.current, moved: false };
    tell("Your changes are dropped.");
  };

  // Fields of a new item are empty at first. That is no mistake yet.
  const told = Object.keys(problems).filter((place) => tried || problems[place] !== BLANK);
  return (
    <form
      ref={form}
      className="editor"
      onKeyDown={shortcut}
      onFocus={(event) => {
        last.current = placeOf(event.target) || last.current;
      }}
      onSubmit={(event) => {
        event.preventDefault();
        if (!outrun) submit(newest);
      }}
      noValidate
    >
      {outrun && (
        <Notice
          kind="error"
          title={`Version ${newest} was saved${other ? ` by ${other}` : ""} after you started`}
          actions={
            <>
              <button type="button" disabled={save.isPending} onClick={() => submit(newest)}>
                Save mine as version {newest + 1}
              </button>
              <button type="button" onClick={() => setDropping(true)}>
                Drop mine
              </button>
              <Link to={`?version=${newest}`}>Read version {newest}</Link>
            </>
          }
        >
          You changed version {draft.base}. If you save yours, version {newest} stays in the list of
          versions.
        </Notice>
      )}
      {save.error && !isConflict(save.error) && (
        <Notice kind="error" title="The text was not saved">
          {save.error.message}
        </Notice>
      )}
      <Form
        value={{
          data,
          saved: saved.data,
          limits: saved.limits,
          lang: saved.language ?? undefined,
          from: campaign.brand?.name || campaign.brief.product_name || undefined,
          problems,
          notes: check.notes,
          tried,
          channels: saved.platforms,
          removed,
          order,
          change: write,
          rearrange: (list, items, gone) => {
            write(list, items);
            setRemoved(gone);
            setOrder((current) => current + 1);
          },
          tell,
        }}
      >
        <Parts parts={parts} />
      </Form>
      <LeftOut items={listAt(data, "left_out")} />
      {draft && (
        <div className="savebar" role="region" aria-label="Unsaved changes">
          {told.length > 0 && (
            <div className="error">
              {count(told.length, "field needs", "fields need")} a change:{" "}
              {told
                .map((place) => (place ? placeLabel(item.kind, place) : problems[place]))
                .slice(0, 3)
                .join("; ")}
              {told.length > 3 && "; ..."}
            </div>
          )}
          <Field
            label="What did you change? (optional)"
            value={note}
            onText={setNote}
            max={NOTE_LIMIT}
          />
          <div className="actions">
            <button type="submit" className="primary" disabled={save.isPending || outrun}>
              {save.isPending ? "Saving..." : `Save as version ${newest + 1}`}
            </button>
            <button type="button" disabled={save.isPending} onClick={() => setDropping(true)}>
              Drop changes
            </button>
          </div>
        </div>
      )}
      {dropping && (
        <Confirm
          title="Drop your changes?"
          confirm="Drop them"
          cancel="Keep editing"
          onCancel={() => setDropping(false)}
          onConfirm={drop}
        >
          The text goes back to version {newest}.
        </Confirm>
      )}
    </form>
  );
}

/** A place in the text that was sent, after the server has sorted the lists in it. */
function placeAfter(place: string, sent: { data: Data }, stored: { data: Data }): string {
  return place.replace(/^(\w+)\.(\d+)/, (same, list: string, index: string) => {
    const item = listAt(sent.data, list)[Number(index)];
    if (typeof item !== "object") return same;
    return `${list}.${followed(item, listAt(stored.data, list), Number(index))}`;
  });
}

/** What the model wrote and code took out, because it broke a rule. Only to read. */
function LeftOut({ items }: { items: unknown[] }) {
  if (items.length === 0) return null;
  return (
    <section className="leftout" aria-labelledby="left-out">
      <h3 id="left-out">Left out</h3>
      <p className="hint">These still broke a rule after the model tried again.</p>
      <ul>
        {items.map((item, index) => (
          <li key={index}>{String(item)}</li>
        ))}
      </ul>
    </section>
  );
}
