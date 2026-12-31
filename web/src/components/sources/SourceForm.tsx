import { type SubmitEvent, useEffect, useId, useRef, useState } from "react";
import { ApiError, type Campaign, conflictWords, isGone } from "../../api/client";
import { SOURCE_LIMITS } from "../../api/limits";
import { type Source, type SourceValues, sourcesApi, useChangeSources } from "../../api/sources";
import { bytesOf, lengthOf, overLimit } from "../../lib/limits";
import { count, number } from "../../lib/text";
import { readTextFile, titleOf } from "../../lib/textfile";
import { Field, FieldFrame, Notice, Problem, focusProblem } from "../ui";

/** A source that is being entered or changed. */
export interface SourceDraft {
  /** The source as it was when the form was opened, or `null` for a new one. */
  source: Source | null;
  /** The revision that the change starts from. */
  base: number;
  values: SourceValues;
}

export const NEW_SOURCE: SourceDraft = {
  source: null,
  base: 0,
  values: { title: "", text: "", url: "", dated: null },
};

export function draftOf(source: Source): SourceDraft {
  const { title, text, url, dated } = source;
  return { source, base: source.revision, values: { title, text, url, dated } };
}

/** Whether the form still says what it said when it was opened. */
export function sameSource({ source, values }: SourceDraft): boolean {
  const before: SourceValues = source ?? NEW_SOURCE.values;
  return (Object.keys(values) as (keyof SourceValues)[]).every(
    (name) => (values[name] ?? "") === (before[name] ?? ""),
  );
}

export function SourceForm({
  campaign,
  draft,
  current,
  others,
  readLimit,
  follow,
  onDraft,
  onSaved,
  onClose,
}: {
  campaign: Campaign;
  draft: SourceDraft;
  /** The source as the server has it now. */
  current: Source | null;
  /** How much room the texts of the other sources take together, in bytes. */
  others: number;
  /** How many bytes of all sources together a step reads. */
  readLimit: number;
  follow: (revision: number) => void;
  onDraft: (draft: SourceDraft) => void;
  onSaved: (title: string) => void;
  onClose: () => void;
}) {
  const { source, base, values } = draft;
  const form = useRef<HTMLFormElement>(null);
  const [checked, setChecked] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const gone = source !== null && current === null;
  const save = useChangeSources(campaign, follow, (body: SourceValues) =>
    source
      ? sourcesApi.update(campaign.id, source.id, { ...body, revision: base })
      : sourcesApi.add(campaign.id, body),
  );
  // Its own save raises the revision too, a moment before the form is closed.
  const own = save.isPending || save.isSuccess;
  const outrun = !own && (gone || (current !== null && current.revision !== base));
  // After the render that marks the field.
  useEffect(() => {
    if (attempts > 0) focusProblem(form.current);
  }, [attempts]);

  const refusal = save.error instanceof ApiError ? save.error : null;
  const badAddress = refusal?.type === "invalid_address" ? refusal.message : undefined;
  const missing = (name: "title" | "text", message: string) =>
    checked && !values[name].trim() ? message : undefined;

  const change = (part: Partial<SourceValues>) => {
    // What the server said was about the values before.
    if (save.error && !outrun) save.reset();
    onDraft({ ...draft, values: { ...values, ...part } });
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (save.isPending || outrun) return;
    setChecked(true);
    if (values.title.trim() && values.text.trim() && fits(values)) {
      save.mutate(values, {
        onSuccess: () => onSaved(values.title.trim()),
        onError: () => setAttempts((number) => number + 1),
      });
    } else setAttempts(attempts + 1);
  };

  const title = source ? `Change ${source.title}` : "New source";
  return (
    <form ref={form} className="sourceform" aria-label={title} onSubmit={submit} noValidate>
      {!source && <h3>{title}</h3>}
      <Field
        label="Title"
        hint="Such as: interview with a customer. A finding that rests on it names it."
        value={values.title}
        onText={(text) => change({ title: text })}
        max={SOURCE_LIMITS.title}
        error={missing("title", "Give it a title")}
        autoFocus
        required
      />
      <TextFile
        onRead={(text, name) => change({ text, title: values.title.trim() ? values.title : name })}
      />
      <SourceText
        value={values.text}
        others={others}
        readLimit={readLimit}
        error={missing("text", "Paste the text, or choose a file")}
        onText={(text) => change({ text })}
      />
      <div className="cells">
        <Field
          label="Address (optional)"
          hint="Where it is from. The app never opens it."
          inputMode="url"
          value={values.url}
          onText={(url) => change({ url })}
          max={SOURCE_LIMITS.url}
          error={badAddress}
        />
        <Field
          label="Date (optional)"
          hint="The day it is from."
          type="date"
          value={values.dated ?? ""}
          onText={(day) => change({ dated: day || null })}
        />
      </div>
      {outrun && (
        <Notice
          kind="error"
          title={`This source was ${gone ? "removed" : "changed"} after you opened it`}
          actions={
            <>
              <button
                type="button"
                onClick={() => {
                  save.reset();
                  onDraft(
                    current ? { ...draft, base: current.revision } : { ...draft, source: null },
                  );
                }}
              >
                {gone ? "Add it again" : "Go on with mine"}
              </button>
              <button type="button" onClick={onClose}>
                Drop mine
              </button>
            </>
          }
        >
          {conflictWords(save.error)} What you see here is on this page only.
        </Notice>
      )}
      {save.error && !outrun && !badAddress && !isGone(save.error) && (
        <Problem title="The source was not saved" error={save.error} />
      )}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending || outrun}>
          {save.isPending ? "Saving..." : "Save"}
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

/** Puts the words of a file into the form. The file itself goes nowhere. */
function TextFile({ onRead }: { onRead: (text: string, title: string) => void }) {
  const id = useId();
  const [problem, setProblem] = useState<string>();
  const [read, setRead] = useState("");
  const choose = async (input: HTMLInputElement) => {
    const file = input.files?.[0];
    if (!file) return;
    setProblem(undefined);
    setRead("");
    try {
      onRead(await readTextFile(file), titleOf(file));
      setRead(`The text is from ${file.name}.`);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : String(error));
    }
    // The same file can be chosen again after it was changed.
    input.value = "";
  };
  return (
    <FieldFrame
      id={id}
      label="Text file (optional)"
      hint="A .txt or .md file. Its words take the place of the text below."
      error={problem}
      notes={
        <p className="hint" role="status">
          {read}
        </p>
      }
    >
      {(shared) => (
        <input
          {...shared}
          type="file"
          accept=".txt,.md,text/plain,text/markdown"
          onChange={(event) => void choose(event.target)}
        />
      )}
    </FieldFrame>
  );
}

function SourceText({
  value,
  others,
  readLimit,
  error,
  onText,
}: {
  value: string;
  others: number;
  readLimit: number;
  error: string | undefined;
  onText: (text: string) => void;
}) {
  const id = useId();
  const length = lengthOf(value);
  const over = overLimit(value, { max: SOURCE_LIMITS.text, per: "text" });
  // The titles and addresses count as well, so the list may cut where this says nothing.
  const cut = readLimit > 0 && bytesOf(value) + others > readLimit;
  return (
    <FieldFrame
      id={id}
      label="Text"
      hint="Paste it here. Put what matters most first."
      error={error ?? over}
      notes={
        cut && (
          <p className="caution">
            {others > 0 ? "All sources together are" : "This text is"} longer than the{" "}
            {number(readLimit)} bytes that a request has room for. After you save, the list says
            what is cut.
          </p>
        )
      }
      count={!over && `${number(length)} of ${count(SOURCE_LIMITS.text, "character")}`}
    >
      {(shared) => (
        <textarea
          {...shared}
          rows={8}
          required
          value={value}
          onChange={(event) => onText(event.target.value)}
        />
      )}
    </FieldFrame>
  );
}

function fits(values: SourceValues): boolean {
  return (Object.keys(SOURCE_LIMITS) as (keyof typeof SOURCE_LIMITS)[]).every(
    (name) => lengthOf(values[name]) <= SOURCE_LIMITS[name],
  );
}
