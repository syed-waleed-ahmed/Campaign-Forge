import type { ReactNode } from "react";
import { Link } from "react-router";
import { type Activity, useActivity } from "../api/activity";
import type { Campaign } from "../api/client";
import type { CampaignStatus } from "../api/launch";
import { STATUSES } from "../components/CampaignStatus";
import { Loading, Problem } from "../components/ui";
import { BRIEF_LABELS, count, list, moment, words } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./History.css";

/** What happened to the campaign, newest first. */
export function History() {
  const campaign = useCurrentCampaign();
  const log = useActivity(campaign.id);
  if (log.isPending) return <Loading what="the history" />;
  const entries = log.data?.pages.flatMap((page) => page.entries) ?? [];
  return (
    <>
      {log.error && (
        <Problem
          title="The history could not be loaded"
          error={log.error}
          retry={() => void log.refetch()}
        />
      )}
      {log.data && entries.length === 0 && (
        <p>Nothing is recorded yet. The history starts with the next change of this campaign.</p>
      )}
      {entries.length > 0 && (
        <ol className="history panel" aria-label="History, newest first">
          {entries.map((entry) => (
            <li key={entry.id}>
              <time dateTime={entry.at}>{moment(entry.at)}</time>
              <div>
                <p>
                  <What entry={entry} campaign={campaign} />
                </p>
                <Note entry={entry} />
              </div>
            </li>
          ))}
        </ol>
      )}
      {log.hasNextPage && (
        <button
          type="button"
          onClick={() => void log.fetchNextPage()}
          disabled={log.isFetchingNextPage}
        >
          {log.isFetchingNextPage ? "Loading..." : "Show more"}
        </button>
      )}
    </>
  );
}

function What({ entry, campaign }: { entry: Activity; campaign: Campaign }): ReactNode {
  const text = <Text entry={entry} campaign={campaign} />;
  switch (entry.kind) {
    case "created":
      return entry.copy_of === null ? "Campaign created" : `Created as a copy of "${entry.copy_of}"`;
    case "brief_changed":
      return `Changed: ${list(entry.fields.map(fieldName))}`;
    case "run_started": {
      // A change of one text or options for it, as a person asked.
      const only = campaign.content.find((item) => item.id === entry.item_id);
      return (
        <>
          <Run entry={entry}>Run started</Run>
          {only && `, only for: ${only.title}`}
        </>
      );
    }
    case "run_stopped":
      return <Run entry={entry}>{`Run ${words(entry.status ?? "stopped")}`}</Run>;
    case "text_edited":
      return <>Edited: {text}</>;
    case "text_restored":
      // A run does it when an earlier version fits the brief again.
      return entry.by === "program" ? (
        <>
          Brought back by a <Run entry={entry}>run</Run>: {text}
        </>
      ) : (
        <>Restored: {text}</>
      );
    case "text_corrected":
      return <>Corrected from the fact sheet: {text}</>;
    case "text_refined":
      return <>Changed on request: {text}</>;
    case "text_picked":
      return <>Picked from options: {text}</>;
    case "text_approved":
      return <>Approved: {text}</>;
    case "approval_withdrawn":
      return <>Approval taken back: {text}</>;
    case "fact_added":
      return <>Fact added: {fact(entry)}</>;
    case "fact_changed":
      return <>Fact changed: {fact(entry)}</>;
    case "fact_removed":
      return <>Fact removed: {fact(entry)}</>;
    case "source_added":
      return `Source added: ${entry.note}`;
    case "source_changed":
      return `Source changed: ${entry.note}`;
    case "source_removed":
      return `Source removed: ${entry.note}`;
    case "status_changed":
      return `Status set to ${statusName(entry.status)}${openPoints(entry.open_points)}`;
    case "archived":
      return "Moved to the archive";
    case "unarchived":
      return "Brought back from the archive";
    case "results_imported":
      return `Results imported: ${entry.note}`;
    case "import_deleted":
      return `Import deleted: ${entry.note}`;
    case "text_delivered":
      return <>Delivered to the webhook: {text}</>;
    case "delivery_failed":
      return <>Not delivered to the webhook: {text}</>;
  }
}

/** What has its name as its note: the line says it already. */
const NAMED: Activity["kind"][] = [
  "results_imported",
  "import_deleted",
  "source_added",
  "source_changed",
  "source_removed",
];

/** The words of a person, or what the program says about its correction or a delivery. */
function Note({ entry: { kind, note } }: { entry: Activity }) {
  if (!note || NAMED.includes(kind)) return null;
  const ours = kind === "text_corrected" || kind === "delivery_failed";
  return ours ? <p className="sub">{note}</p> : <blockquote>{note}</blockquote>;
}

/** The names of what can change in a campaign besides its brief. */
const FIELDS: Record<string, string> = {
  ...BRIEF_LABELS,
  exclusions: "What must not be said",
  workflow: "Campaign type",
  skip_steps: "Skipped steps",
};

function fieldName(field: string): string {
  return (FIELDS[field] ?? words(field)).toLowerCase();
}

function statusName(status: string | null): string {
  return STATUSES[status as CampaignStatus].name;
}

/** Only a campaign that went live has a number, and it can be 0. */
function openPoints(open: number | null): string {
  if (open === null) return "";
  return open > 0 ? ` with ${count(open, "open point")}` : " with no open points";
}

function Run({ entry, children }: { entry: Activity; children: string }) {
  return entry.run_id ? <Link to={`/runs/${entry.run_id}`}>{children}</Link> : children;
}

/** The name of a fact with its value, and with the one before if that was another. */
function fact({ fact, before, after }: Activity): ReactNode {
  if (before === null || after === null || before === after) {
    return (
      <>
        {fact}, <q>{after ?? before}</q>
      </>
    );
  }
  return (
    <>
      {fact}, from <q>{before}</q> to <q>{after}</q>
    </>
  );
}

/** The version of a text that an entry is about. */
function Text({ entry, campaign }: { entry: Activity; campaign: Campaign }) {
  const item = campaign.content.find((candidate) => candidate.id === entry.item_id);
  const version = `version ${entry.version ?? "?"}`;
  if (!item) return `a text, ${version}`;
  const older = entry.version !== null && entry.version !== item.version;
  return (
    <Link
      to={`/campaigns/${campaign.id}/content/${item.id}${older ? `?version=${entry.version}` : ""}`}
    >
      {item.title}, {version}
    </Link>
  );
}
