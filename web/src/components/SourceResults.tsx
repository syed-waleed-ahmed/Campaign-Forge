import { useMutation } from "@tanstack/react-query";
import { type ReactNode, type SubmitEvent, useRef, useState } from "react";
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
import { Check } from "./Check";
import { MetricsTable } from "./MetricsTable";
import { Totals } from "./SourceTotals";
import { textRows } from "./TextResults";
import { Field, Notice, Problem } from "./ui";

/** Ask a service, see what it says, and only then save it. */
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
  if (source.problem) {
    return (
      <Notice kind="warning" title={`${source.name} cannot be asked`}>
        {source.problem}
      </Notice>
    );
  }
  const submit = (
    <button ref={button} type="submit" disabled={preview.isPending}>
      Get results <span className="hidden">from {source.name}</span>
    </button>
  );
  return (
    <div className="import">
      {source.counts === "visits" ? (
        <Days
          campaign={campaign}
          onDays={(first, last) => {
            if (preview.isPending) return;
            ask({ first_day: first, last_day: last, link_names: asked?.link_names ?? [] });
          }}
        >
          {submit}
        </Days>
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            ask({});
          }}
        >
          {submit}
        </form>
      )}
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
      {preview.data && asked && (
        <Check
          key={preview.submittedAt}
          name={source.name}
          rows={preview.data.rows}
          known={preview.data.same_as !== null}
          saving={save.isPending}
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
        >
          {preview.data.same_as && (
            <Notice kind="warning" title="These numbers are here already">
              {source.name} gave the same ones on {moment(preview.data.same_as.created_at)}.
            </Notice>
          )}
          {preview.data.counts === "visits" ? (
            <Visits
              campaign={campaign}
              name={source.name}
              preview={preview.data}
              onNames={(names) => ask({ ...asked, link_names: names })}
            />
          ) : (
            <Totals campaign={campaign} source={source} preview={preview.data} />
          )}
        </Check>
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

/** The period that a service is asked about. */
function Days({
  campaign,
  onDays,
  children,
}: {
  campaign: Campaign;
  onDays: (first: string, last: string) => void;
  /** The button. */
  children: ReactNode;
}) {
  const [typed, setTyped] = useState<{ first?: string; last?: string }>({});
  const usual = usualDays(campaign.dates.start, campaign.created_at);
  const first = typed.first ?? usual.first;
  const last = typed.last ?? usual.last;
  const reversed = first !== "" && last !== "" && last < first;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (first && last && !reversed) onDays(first, last);
  };
  return (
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
      {children}
    </form>
  );
}

/** What a service counted on the website. */
function Visits({
  campaign,
  name,
  preview,
  onNames,
}: {
  campaign: Campaign;
  name: string;
  preview: VisitsPreview;
  onNames: (names: string[]) => void;
}) {
  const { channels, left_out: leftOut, namesakes, texts, total } = preview;
  const days = daysText(preview.first_day, preview.last_day);
  return (
    <>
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
      {preview.replaced > 0 && !preview.same_as && (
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
    </>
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
