import { type ReactNode, useId, useRef, useState } from "react";
import type { Campaign } from "../api/client";
import { type Results as ResultsData, useResults } from "../api/results";
import { DaysChart } from "../components/DaysChart";
import { ImportForm, Imports } from "../components/ImportResults";
import { MetricsTable } from "../components/MetricsTable";
import { TaggedLinks } from "../components/TaggedLinks";
import { Targets } from "../components/Targets";
import { TestSizes, TextResults } from "../components/TextResults";
import { Loading, Problem } from "../components/ui";
import { daysText } from "../lib/metrics";
import { useMay } from "../lib/may";
import { count, list } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./Results.css";

export function Results() {
  const campaign = useCurrentCampaign();
  const results = useResults(campaign.id);
  if (results.isPending) return <Loading what="the results" />;
  if (!results.data) {
    return (
      <Problem
        title="The results could not be loaded"
        error={results.error}
        retry={() => void results.refetch()}
      />
    );
  }
  return <ResultsPage campaign={campaign} results={results.data} />;
}

function ResultsPage({ campaign, results }: { campaign: Campaign; results: ResultsData }) {
  const top = useRef<HTMLHeadingElement>(null);
  const [said, setSaid] = useState("");
  // What was changed is at the bottom, what it changed is at the top.
  const changed = (what: string) => {
    setSaid(what);
    top.current?.focus();
  };
  const { texts, tests } = results;
  const hasData = results.imports.length > 0;
  const mayEdit = useMay("edit");
  const files = (hasData || mayEdit) && (
    <Part title={hasData ? "Imported files" : "Import a file"}>
      {hasData && <Imports campaign={campaign} results={results} onDeleted={changed} />}
      {mayEdit && <ImportForm campaign={campaign} onSaved={changed} />}
    </Part>
  );
  const links = (
    <Part
      title="Links for your texts"
      about="A link that carries the channel, the campaign, the text and its version in utm tags. Web analytics reads them, and so does the import."
    >
      <TaggedLinks campaign={campaign} />
    </Part>
  );
  return (
    <div className="results">
      <section className="panel" aria-labelledby="results">
        <h2 id="results" ref={top} tabIndex={-1}>
          {hasData ? "By channel" : "No results yet"}
        </h2>
        <p role="status" className={said ? "said" : "hidden"}>
          {said}
        </p>
        {hasData ? (
          <Channels results={results} />
        ) : mayEdit ? (
          <WhatToImport />
        ) : (
          <p className="lead">
            This page shows what your campaign did, from the reports of your ad, mail and analytics
            tools. An editor can import them.
          </p>
        )}
      </section>
      {!hasData && files}
      {!hasData && links}
      <Part title="Targets" about="What you want to reach with this campaign as a whole.">
        <Targets campaign={campaign} targets={results.targets} />
      </Part>
      {hasData && (
        <Part
          title="By text"
          about={
            texts.length > 0
              ? "From the rows that name an ad, a post or an email and its version."
              : "No row of your files names a text of this campaign. Publish with the links below: the report of your web analytics can then have a column with utm_content."
          }
        >
          {texts.length > 0 && <TextResults campaign={campaign} texts={texts} />}
          {results.unknown_rows > 0 && (
            <p className="hint">
              {count(results.unknown_rows, "row names", "rows name")} something else:{" "}
              {list(results.unknown_tags)}.
            </p>
          )}
        </Part>
      )}
      {tests.length > 0 && (
        <Part title="Size of a test">
          <TestSizes tests={tests} />
        </Part>
      )}
      {hasData && files}
      {hasData && links}
    </div>
  );
}

function Part({ title, about, children }: { title: string; about?: string; children: ReactNode }) {
  const id = useId();
  return (
    <section className="panel" aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {about && <p className="lead">{about}</p>}
      {children}
    </section>
  );
}

function Channels({ results }: { results: ResultsData }) {
  const { channels, days, total } = results;
  const first = days[0]?.name;
  const last = days[days.length - 1]?.name;
  return (
    <>
      <p>
        {first && last && `${daysText(first, last)}, `}
        from {count(results.imports.length, "imported file")}. Only these numbers count here; nothing
        is estimated.
      </p>
      <MetricsTable
        label="Results by channel"
        first="Channel"
        rows={channels.map((row) => ({ key: row.name, name: row.name, metrics: row }))}
        total={channels.length > 1 ? total : null}
      />
      <p className="hint">
        A dash means that your files do not say it, or that it would be a division by zero.
        {channels.length > 1 &&
          " A total needs the number of every channel: write 0 in the file where there was none."}{" "}
        Money is in the currency of your files.
      </p>
      {days.length > 1 && <DaysChart days={days} />}
    </>
  );
}

function WhatToImport() {
  return (
    <>
      <p className="lead">
        This page shows what your campaign did, from the reports of your ad, mail and analytics tools.
        It shows only numbers that you import.
      </p>
      <p className="lead">
        Save a report as CSV with one row for each day and channel. It needs a column for the day, one
        for the channel, and at least one of impressions, clicks, conversions, spend and revenue. A
        column with utm_content is optional: it tells which text a row belongs to.
      </p>
      <pre className="example">
        {"Day,Channel,utm_content,Impressions,Clicks,Spend\n2026-12-29,Facebook,ads-1-v1,1200,31,14.50"}
      </pre>
    </>
  );
}
