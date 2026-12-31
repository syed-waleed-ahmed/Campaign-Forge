import { useMutation } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { type Campaign, type ContentSummary, type Run, api } from "../api/client";
import { useStoreCampaign } from "../api/queries";
import { BrandLine } from "../components/brands/BrandLine";
import { Exports } from "../components/Exports";
import { Confirm, Notice, Problem, State, Tag, When } from "../components/ui";
import { useMay } from "../lib/may";
import {
  blocksNewRun,
  changedSettings,
  count,
  duration,
  list,
  runLabel,
  runMark,
  older,
  settingNames,
  stepState,
} from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./ContentList.css";

const ORIGINS = {
  generated: "Generated",
  edited: "Edited",
  restored: "Restored",
  copied: "Copied",
  refined: "Changed on request",
  variation: "Picked from options",
  corrected: "Corrected",
};

export function ContentList() {
  const campaign = useCurrentCampaign();
  const { run, content } = campaign;
  const outdated = content.filter((item) => item.outdated).length;
  const changed = changedSettings(content);
  const mayEdit = useMay("edit");
  const canWrite = mayEdit && campaign.missing.length === 0 && !blocksNewRun(run);
  const old = outdated > 0 && !run?.running && (
    <Notice
      kind="warning"
      title={`${count(outdated, "text was", "texts were")} written for ${older(changed)}`}
      actions={mayEdit && <Link to={`/campaigns/${campaign.id}/plan`}>Plan a new run</Link>}
    >
      {settingNames(changed)} changed after that. Approve what still fits, or generate them again.
    </Notice>
  );
  const panel = run && <RunPanel key={run.id} campaign={campaign} run={run} />;
  if (content.length === 0) {
    return (
      <>
        {panel}
        {!run?.running && (
          <div className="empty">
            <h2>{run ? "This campaign has no texts yet" : "Nothing has been generated yet"}</h2>
            <p>The texts appear here, each one as soon as it is finished.</p>
            <Link className="button primary" to={`/campaigns/${campaign.id}/plan`}>
              Open the plan
            </Link>
          </div>
        )}
      </>
    );
  }
  return (
    // A run that is over is a note at the side. Any other one comes first.
    <div className={!run || isOver(run) ? "content-page" : "content-page going"}>
      {panel}
      <div>
        {old}
        <table className="texts">
          <caption className="hidden">Texts of this campaign</caption>
          <thead>
            <tr>
              <th scope="col">Text</th>
              <th scope="col">Approval</th>
              <th scope="col" className="wide">
                Version
              </th>
              <th scope="col" className="wide">
                Written
              </th>
              {canWrite && (
                <th scope="col">
                  <span className="hidden">Write again</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {content.map((item) => (
              <TextRow key={item.id} campaign={campaign.id} item={item} canWrite={canWrite} />
            ))}
          </tbody>
        </table>
      </div>
      <div className="more">
        {campaign.brand?.name && <BrandLine campaign={campaign} brand={campaign.brand.name} />}
        <Exports campaign={campaign} />
      </div>
    </div>
  );
}

function TextRow({
  campaign,
  item,
  canWrite,
}: {
  campaign: string;
  item: ContentSummary;
  canWrite: boolean;
}) {
  return (
    <tr>
      <td>
        <Link className="open" id={item.id} to={`/campaigns/${campaign}/content/${item.id}`}>
          {item.title}
        </Link>{" "}
        {item.outdated && <Tag kind="warning">Older {list(item.outdated_by)}</Tag>}{" "}
        {item.critic_passed === false && <Tag kind="warning">Critic has doubts</Tag>}{" "}
        {item.simulated && <Tag>Simulated</Tag>}
        <span className="sub narrow">
          Version {item.version}, {ORIGINS[item.origin].toLowerCase()},{" "}
          <When at={item.updated_at} />
        </span>
      </td>
      <td>
        {item.review === "approved" ? (
          <State mark="done">Approved</State>
        ) : item.review === null ? (
          <span className="sub">Not needed</span>
        ) : (
          <State mark="open">Not approved</State>
        )}
      </td>
      <td className="wide">
        {item.version} <span className="sub">{ORIGINS[item.origin]}</span>
      </td>
      <td className="when wide">
        <When at={item.updated_at} />
      </td>
      {canWrite && (
        <td className="actions-cell">
          <Link
            className="button quiet"
            to={`/campaigns/${campaign}/plan?only=${encodeURIComponent(item.name)}`}
            aria-describedby={item.id}
            title="Write again"
          >
            <RefreshCw />
            <span className="hidden">Write again</span>
          </Link>
        </td>
      )}
    </tr>
  );
}

function isOver(run: Run): boolean {
  return run.status === "completed" && !run.running;
}

export function RunPanel({ campaign, run }: { campaign: Campaign; run: Run }) {
  const store = useStoreCampaign();
  const mayEdit = useMay("edit");
  const [asking, setAsking] = useState(false);
  const resume = useMutation({ mutationFn: () => api.resume(campaign.id), onSuccess: store });
  const cancel = useMutation({ mutationFn: () => api.cancel(campaign.id), onSuccess: store });
  // What was taken over is not work of this run.
  const own = run.steps.filter((step) => !step.taken_from);
  const taken = run.steps.length - own.length;
  const done = own.filter((step) => step.status !== "pending" && step.status !== "running");
  const over = isOver(run);
  const only = campaign.content.find((item) => item.id === run.change?.content_id);
  const usage = `${count(run.llm_calls, "model call")}, ${count(run.total_tokens, "token")}${
    run.usage_complete ? "" : " or more (the provider did not report all)"
  }`;

  return (
    <section className="run panel" aria-labelledby="run">
      <h2 id="run">
        <span role="status">
          <State mark={runMark(run.status)}>
            {over ? "Last run completed" : runLabel(run.status)}
            {run.running && run.steps.length > 0 && `: ${done.length} of ${own.length} steps`}
          </State>
        </span>
      </h2>
      {run.running && own.length > 0 && (
        // The heading says it in words.
        <progress max={own.length} value={done.length} aria-hidden="true" />
      )}
      <p className="hint">
        Started <When at={run.started_at} />
        {only && `, only for: ${only.title}`}. {usage}.
        {taken > 0 && ` ${count(taken, "step was", "steps were")} taken over from earlier runs.`}{" "}
        <Link to={`/runs/${run.id}`}>Details of this run</Link>
      </p>
      <Reason run={run} />
      <details open={!over}>
        <summary>Steps</summary>
        <ul className="steps">
          {run.steps.map((step) => {
            const { label, mark } = stepState(step.taken_from ? "taken_over" : step.status);
            return (
              <li key={step.id}>
                <State mark={mark}>
                  {step.name} <span className="sub">{label}</span>
                </State>
                {step.error && <p className="error">{step.error}</p>}
              </li>
            );
          })}
        </ul>
      </details>
      {resume.error && <Problem title="The run was not resumed" error={resume.error} />}
      {cancel.error && <Problem title="The run was not cancelled" error={cancel.error} />}
      {mayEdit && (run.can_resume || run.can_cancel) && (
        <div className="actions">
          {run.can_resume && (
            <button
              type="button"
              className="primary"
              disabled={resume.isPending}
              onClick={() => resume.mutate()}
            >
              Resume
            </button>
          )}
          {run.can_cancel && (
            <button type="button" disabled={cancel.isPending} onClick={() => setAsking(true)}>
              Cancel the run
            </button>
          )}
        </div>
      )}
      {asking && (
        <Confirm
          title="Cancel this run?"
          confirm="Cancel the run"
          cancel="Let it go on"
          onCancel={() => setAsking(false)}
          onConfirm={() => {
            setAsking(false);
            cancel.mutate();
          }}
        >
          It cannot be resumed after that. Texts that are finished stay in the campaign.
        </Confirm>
      )}
    </section>
  );
}

/** Why the run is not going on, and what helps. */
function Reason({ run }: { run: Run }) {
  if (run.running || run.status === "completed" || run.status === "cancelled") return null;
  const wait = run.resume_after ? ` The provider asks to wait ${duration(run.resume_after)}.` : "";
  const text = run.error ?? run.reason;
  return (
    <Notice kind={run.status === "failed" ? "error" : "warning"}>
      {text && <p>{text}</p>}
      <p>
        {run.status === "interrupted" && "The server stopped during this run."}
        {wait}
        {run.can_resume && " Resuming goes on after the last finished step."}
      </p>
    </Notice>
  );
}
