import { useMutation } from "@tanstack/react-query";
import { type ReactNode, type SubmitEvent, useEffect, useId, useRef, useState } from "react";
import type { Campaign } from "../api/client";
import { useChangeResults } from "../api/results";
import {
  type LeftOut,
  type Limit,
  type Question,
  type Source,
  type VisitsPreview,
  sourcesApi,
} from "../api/resultSources";
import { daysText } from "../lib/metrics";
import { limitText, namesIn, usualDays } from "../lib/sources";
import { count, list, moment } from "../lib/text";
import { MetricsTable } from "./MetricsTable";
import { textRows } from "./TextResults";
import { Field, Notice, Problem } from "./ui";

/** Ask a service for a period, see what it says, and only then save it. */
export function SourceForm({
  campaign,
  source,
  onSaved,
}: {
  campaign: Campaign;
  source: Source;
  onSaved: (said: string) => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const [typed, setTyped] = useState<{ first?: string; last?: string }>({});
  const usual = usualDays(campaign.dates.start, campaign.created_at);
  const first = typed.first ?? usual.first;
  const last = typed.last ?? usual.last;
  const reversed = first !== "" && last !== "" && last < first;
  const preview = useMutation({
    mutationFn: (question: Question) => sourcesApi.preview(campaign.id, source.id, question),
  });
  const save = useChangeResults(campaign.id, (seen: { question: Question; fingerprint: string }) =>
    sourcesApi.save(campaign.id, source.id, seen.question, seen.fingerprint),
  );
  const asked = preview.variables;

  const ask = (question: Question) => {
    save.reset();
    preview.mutate(question);
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (!first || !last || reversed || preview.isPending) return;
    ask({ first_day: first, last_day: last, link_names: asked?.link_names ?? [] });
  };
  if (source.problem) {
    return (
      <Notice kind="warning" title={`${source.name} cannot be asked`}>
        {source.problem}
      </Notice>
    );
  }
  return (
    <div className="import">
      <form className="line-form" onSubmit={submit} noValidate>
        <Field
          type="date"
          label="From"
          value={first}
          error={first ? undefined : "Enter a day"}
          onText={(value) => setTyped({ ...typed, first: value })}
        />
        <Field
          type="date"
          label="To"
          value={last}
          error={last ? (reversed ? "This is before the first day" : undefined) : "Enter a day"}
          onText={(value) => setTyped({ ...typed, last: value })}
        />
        <button ref={button} type="submit" disabled={preview.isPending}>
          Get results
        </button>
      </form>
      {preview.isPending && (
        <p className="loading" role="status">
          Asking {source.name}...
        </p>
      )}
      {preview.error && asked && (
        <Problem
          title={`There are no numbers of ${source.name}`}
          error={preview.error}
          retry={() => ask(asked)}
        />
      )}
      {preview.data && asked && preview.data.counts === "visits" && (
        <Check
          key={preview.submittedAt}
          campaign={campaign}
          name={source.name}
          preview={preview.data}
          saving={save.isPending}
          onNames={(names) => ask({ ...asked, link_names: names })}
          onSave={() =>
            save.mutate(
              { question: asked, fingerprint: preview.data.fingerprint },
              {
                onSuccess: () => {
                  onSaved(`${count(preview.data.rows, "row")} of ${source.name} saved.`);
                  preview.reset();
                },
              },
            )
          }
          onCancel={() => {
            preview.reset();
            save.reset();
            button.current?.focus();
          }}
        />
      )}
      {save.error && asked && (
        <Notice
          kind="error"
          title="Nothing was saved"
          actions={
            <button type="button" onClick={() => ask(asked)}>
              Get the results again
            </button>
          }
        >
          {save.error.message}
        </Notice>
      )}
    </div>
  );
}

function Check({
  campaign,
  name,
  preview,
  saving,
  onNames,
  onSave,
  onCancel,
}: {
  campaign: Campaign;
  name: string;
  preview: VisitsPreview;
  saving: boolean;
  onNames: (names: string[]) => void;
  onSave: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const { channels, left_out: leftOut, namesakes, same_as: known, texts, total } = preview;
  const days = daysText(preview.first_day, preview.last_day);
  return (
    <section className="check" aria-labelledby={id}>
      <h3 id={id} ref={heading} tabIndex={-1}>
        Check {name}
      </h3>
      <p>
        {total
          ? `${count(preview.rows, "row")}, ${days}: ${count(total.visits ?? 0, "visit")} and ${count(total.key_events ?? 0, "key event")}.`
          : `No visit came through a link of a text of this campaign, ${days}.`}
        {preview.time_zone && ` A day is a day in the time zone ${preview.time_zone}.`}
      </p>
      {!total && (
        <p className="hint">
          Only visits through the links below are found, because they name the text in utm_content.
          It can take one or two days until {name} shows a visit.
        </p>
      )}
      {known && (
        <Notice kind="warning" title="These numbers are here already">
          {known.name} gave the same ones on {moment(known.created_at)}.
        </Notice>
      )}
      {namesakes.length > 0 && (
        <Notice kind="warning" title="Another campaign has the same name in its links">
          The visits of {list(namesakes)} cannot be told apart from those of this campaign.
        </Notice>
      )}
      {preview.shared && (
        <p className="hint">
          Everyone who uses this server reads the same property of {name}, so links of somebody else
          with the same campaign name count here too and cannot be told apart.
        </p>
      )}
      {leftOut.length > 0 && (
        <Notice
          kind="warning"
          title={`${count(sum(leftOut), "visit is", "visits are")} left out`}
        >
          <ul>
            {leftOut.map((group) => (
              <li key={group.reason}>{reasonText(group)}</li>
            ))}
          </ul>
        </Notice>
      )}
      {preview.replaced > 0 && !known && (
        <Notice title={`${count(preview.replaced, "earlier row is", "earlier rows are")} replaced`}>
          They are from an earlier answer of {name} about the same days.
        </Notice>
      )}
      <Limits name={name} limits={preview.limits} />
      {channels.length > 0 && (
        <MetricsTable
          label={`Channels in ${name}`}
          first="Channel"
          rows={channels.map((row) => ({ key: row.name, name: row.name, metrics: row }))}
          total={channels.length > 1 ? total : null}
        />
      )}
      {texts.length > 0 && (
        <details>
          <summary>{count(texts.length, "text")} with visits</summary>
          <MetricsTable label={`Texts in ${name}`} first="Text" rows={textRows(campaign, texts)} />
        </details>
      )}
      <Names names={preview.link_names} onNames={onNames} />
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

/** Links that are out already keep the name that the campaign had when they were made. */
function Names({ names, onNames }: { names: string[]; onNames: (names: string[]) => void }) {
  const [typed, setTyped] = useState(names.join(", "));
  const wanted = namesIn(typed);
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (wanted.length > 0) onNames(wanted);
  };
  return (
    <details>
      <summary>Name in the links: {list(names)}</summary>
      <form className="line-form" onSubmit={submit} noValidate>
        <Field
          label="Names in utm_campaign"
          hint="If the campaign had another name when you published its links, add it after a comma."
          value={typed}
          error={wanted.length > 0 ? undefined : "Enter a name"}
          onText={setTyped}
        />
        <button type="submit">Get results for these names</button>
      </form>
    </details>
  );
}

/** What limits the trust in the numbers of a service. */
export function Limits({ name, limits }: { name: string; limits: Limit[] }) {
  if (limits.length === 0) return null;
  return (
    <Notice title={`About the numbers of ${name}`}>
      <ul>
        {limits.map((limit) => (
          <li key={limit.kind}>{limitText(limit)}</li>
        ))}
      </ul>
    </Notice>
  );
}

const sum = (groups: LeftOut[]) => groups.reduce((all, group) => all + group.visits, 0);

function reasonText({ reason, visits, names }: LeftOut): ReactNode {
  const said = count(visits, "visit");
  switch (reason) {
    case "unknown_text":
      return `${said}: the link names a text that is not in this campaign, ${list(names)}.`;
    case "no_text":
      return `${said}: the link names this campaign, but no text in utm_content.`;
    case "other_campaign":
      return `${said}: the link is one of Campaign Forge and names another campaign, ${list(names)}.`;
  }
}
