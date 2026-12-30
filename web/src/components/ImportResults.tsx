import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, type Campaign } from "../api/client";
import {
  type ChosenFile,
  type Import,
  type Preview,
  type Results,
  resultsApi,
  useChangeResults,
} from "../api/results";
import { useMay } from "../lib/may";
import { METRICS, dayText, daysText } from "../lib/metrics";
import { count, list, moment } from "../lib/text";
import { MetricsTable } from "./MetricsTable";
import { Confirm, Notice, Problem } from "./ui";

interface Reading {
  file: ChosenFile;
  /** Whether 03/04 is in April. `null` as long as the file leaves no doubt. */
  dayFirst: boolean | null;
}

/** Choose a file, see what was understood, and only then save it. */
export function ImportForm({
  campaign,
  onSaved,
}: {
  campaign: Campaign;
  onSaved: (said: string) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const preview = useMutation({
    mutationFn: ({ file, dayFirst }: Reading) => resultsApi.preview(campaign.id, file, dayFirst),
  });
  const save = useChangeResults(campaign.id, ({ file, dayFirst }: Reading) =>
    resultsApi.save(campaign.id, file, dayFirst),
  );
  const reading = preview.variables;
  const unclear =
    preview.error instanceof ApiError && preview.error.type === "ambiguous_dates"
      ? preview.error.details[0]
      : undefined;

  const read = (next: Reading) => {
    save.reset();
    preview.mutate(next);
  };
  const choose = async (file: File | undefined) => {
    if (!file) return;
    const data = new Blob([await file.arrayBuffer()], { type: "text/csv" });
    read({ file: { name: file.name, data }, dayFirst: null });
  };
  const over = () => {
    preview.reset();
    save.reset();
    if (input.current) input.current.value = "";
  };

  return (
    <div className="import">
      <div className="field">
        <label htmlFor={id}>CSV file</label>
        <p className="hint" id={`${id}-hint`}>
          You see what was understood before anything is saved.
        </p>
        <input
          ref={input}
          id={id}
          type="file"
          accept=".csv,.tsv,.txt,text/csv"
          aria-describedby={`${id}-hint`}
          onChange={(event) => void choose(event.target.files?.[0])}
        />
      </div>
      {preview.isPending && (
        <p className="loading" role="status">
          Reading the file...
        </p>
      )}
      {unclear !== undefined && reading && (
        <DateOrder example={unclear} onAnswer={(dayFirst) => read({ ...reading, dayFirst })} />
      )}
      {preview.error && unclear === undefined && (
        <Problem title="This file cannot be imported" error={preview.error} />
      )}
      {preview.data && reading && (
        <Check
          key={`${reading.file.name}-${String(reading.dayFirst)}`}
          name={reading.file.name}
          preview={preview.data}
          saving={save.isPending}
          onSave={() =>
            save.mutate(reading, {
              onSuccess: () => {
                onSaved(`${count(preview.data.rows, "row")} of ${reading.file.name} saved.`);
                over();
              },
            })
          }
          onCancel={() => {
            over();
            input.current?.focus();
          }}
        />
      )}
      {save.error && <Problem title="Nothing was saved" error={save.error} />}
    </div>
  );
}

/** The one thing that code cannot know: which number of a date is the month. */
function DateOrder({ example, onAnswer }: { example: string; onAnswer: (first: boolean) => void }) {
  return (
    <Notice
      kind="warning"
      title={`Which day is ${example}?`}
      actions={[true, false].map((dayFirst) => (
        <button key={String(dayFirst)} type="button" onClick={() => onAnswer(dayFirst)}>
          {readAs(example, dayFirst)}
        </button>
      ))}
    >
      The dates of this file can be read in two ways.
    </Notice>
  );
}

function readAs(example: string, dayFirst: boolean): string {
  const [one = "", two = "", year = ""] = example.split(/\D+/);
  const [day, month] = dayFirst ? [one, two] : [two, one];
  return dayText(`${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`);
}

function fieldName(field: Preview["columns"][number]["field"]): string {
  switch (field) {
    case "day":
      return "Day";
    case "channel":
      return "Channel";
    case "tag":
      return "Text";
    default:
      return METRICS[field].label;
  }
}

function Check({
  name,
  preview,
  saving,
  onSave,
  onCancel,
}: {
  name: string;
  preview: Preview;
  saving: boolean;
  onSave: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const known = preview.same_as;
  return (
    <section className="check" aria-labelledby={id}>
      <h3 id={id} ref={heading} tabIndex={-1}>
        Check {name}
      </h3>
      <p>
        {preview.first_day && preview.last_day
          ? `${count(preview.rows, "row")}, ${daysText(preview.first_day, preview.last_day)}.`
          : "No row of this file can be read."}{" "}
        {preview.missing.length > 0 &&
          `Not in the file: ${list(preview.missing.map((field) => METRICS[field].label.toLowerCase()))}.`}
      </p>
      {known && (
        <Notice kind="warning" title="These numbers are here already">
          {known.name}, imported on {moment(known.created_at)}, has the same rows.
        </Notice>
      )}
      {preview.skipped > 0 && (
        <Notice kind="warning" title={`${count(preview.skipped, "row is", "rows are")} left out`}>
          <ul>
            {preview.skipped_rows.map((row) => (
              <li key={row.line}>
                Line {row.line}: {row.reason}
              </li>
            ))}
            {preview.skipped > preview.skipped_rows.length && (
              <li>And {count(preview.skipped - preview.skipped_rows.length, "more", "more")}.</li>
            )}
          </ul>
        </Notice>
      )}
      {preview.replaced > 0 && !known && (
        <Notice
          title={`${count(preview.replaced, "earlier row is", "earlier rows are")} replaced`}
        >
          They have the same day and channel. If you delete this import, they count again.
        </Notice>
      )}
      {preview.channels.length > 0 && (
        <MetricsTable
          label={`Channels in ${name}`}
          first="Channel"
          rows={preview.channels.map((row) => ({ key: row.name, name: row.name, metrics: row }))}
          total={preview.channels.length > 1 ? preview.total : null}
        />
      )}
      <details>
        <summary>How the columns were read</summary>
        <dl className="columns">
          {preview.columns.map((column) => (
            <div key={column.field}>
              <dt>{column.header}</dt>
              <dd>{fieldName(column.field)}</dd>
            </div>
          ))}
          {preview.unused.map((header) => (
            <div key={header}>
              <dt>{header}</dt>
              <dd>Not used</dd>
            </div>
          ))}
        </dl>
      </details>
      {(preview.matched > 0 || preview.unknown_tags.length > 0) && (
        <p>
          {count(preview.matched, "row names", "rows name")} a text of this campaign.{" "}
          {preview.unknown_tags.length > 0 &&
            `Not a text of it: ${list(preview.unknown_tags)}. Those rows count for their channel only.`}
        </p>
      )}
      <div className="actions">
        {preview.rows > 0 && !known && (
          <button type="button" className="primary" disabled={saving} onClick={onSave}>
            Save {count(preview.rows, "row")}
          </button>
        )}
        <button type="button" onClick={onCancel}>
          {known || preview.rows === 0 ? "Close" : "Do not save"}
        </button>
      </div>
    </section>
  );
}

/** Every answer of a service has the same name, so its days say which one it is. */
function nameOf(entry: Import): string {
  return entry.source === "file"
    ? entry.name
    : `${entry.name}, ${daysText(entry.first_day, entry.last_day)}`;
}

export function Imports({
  campaign,
  results,
  onDeleted,
}: {
  campaign: Campaign;
  results: Results;
  onDeleted: (said: string) => void;
}) {
  const [asked, setAsked] = useState<Import | null>(null);
  const mayEdit = useMay("edit");
  const remove = useChangeResults(campaign.id, (entry: Import) =>
    resultsApi.deleteImport(campaign.id, entry.id),
  );
  return (
    <>
      <ul className="imports">
        {results.imports.map((entry) => (
          <li key={entry.id}>
            <div>
              <strong>{entry.name}</strong>
              <p className="sub">
                {daysText(entry.first_day, entry.last_day)}. {count(entry.rows, "row")}
                {entry.counted < entry.rows &&
                  `, ${entry.rows - entry.counted} replaced by a newer import`}
                {entry.skipped > 0 && `, ${entry.skipped} left out`}. Imported{" "}
                {moment(entry.created_at)}.
              </p>
            </div>
            {mayEdit && (
              <button type="button" disabled={remove.isPending} onClick={() => setAsked(entry)}>
                Delete <span className="hidden">{nameOf(entry)}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
      {remove.error && <Problem title="Nothing was deleted" error={remove.error} />}
      {asked && (
        <Confirm
          title={`Delete ${nameOf(asked)}?`}
          confirm="Delete the import"
          cancel="Keep it"
          onCancel={() => setAsked(null)}
          onConfirm={() => {
            setAsked(null);
            remove.mutate(asked, { onSuccess: () => onDeleted(`${nameOf(asked)} was deleted.`) });
          }}
        >
          Its {count(asked.rows, "row")} will be gone from every number on this page. What it
          replaced counts again{asked.source !== "file" && ", as far as it is still in the list"}.
        </Confirm>
      )}
    </>
  );
}
