import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { type Campaign, type Run, api } from "../api/client";
import { useStoreCampaign } from "../api/queries";
import { BrandLine } from "../components/brands/BrandLine";
import { Confirm, Notice, Problem, State, Tag } from "../components/ui";
import {
  blocksNewRun,
  changedSettings,
  count,
  list,
  moment,
  runLabel,
  runMark,
  settingNames,
  stepState,
} from "../lib/text";
import { useCurrentCampaign } from "./Campaign";

const ORIGINS = {
  generated: "Generated",
  edited: "Edited",
  restored: "Restored",
  copied: "Copied",
  corrected: "Corrected",
};

export function ContentList() {
  const campaign = useCurrentCampaign();
  const { run, content } = campaign;
  const outdated = content.filter((item) => item.outdated).length;
  const changed = changedSettings(content);
  const canWrite = campaign.missing.length === 0 && !blocksNewRun(run);
  return (
    <>
      {run && <RunPanel key={run.id} campaign={campaign} run={run} />}
      {outdated > 0 && !run?.running && (
        <Notice
          kind="warning"
          title={`${count(outdated, "text was", "texts were")} written for an older ${list(changed)}`}
          actions={<Link to={`/campaigns/${campaign.id}/plan`}>Plan a new run</Link>}
        >
          {settingNames(changed)} changed after that. Approve what still fits, or generate them again.
        </Notice>
      )}
      {content.length === 0 && !run?.running && (
        <div className="empty">
          <h2>{run ? "This campaign has no texts yet" : "Nothing has been generated yet"}</h2>
          <p>The texts appear here, each one as soon as it is finished.</p>
          <Link className="button primary" to={`/campaigns/${campaign.id}/plan`}>
            Open the plan
          </Link>
        </div>
      )}
      {content.length > 0 && (
        <>
          <table className="texts">
            <caption className="hidden">Texts of this campaign</caption>
            <thead>
              <tr>
                <th scope="col">Text</th>
                <th scope="col">Newest version</th>
                <th scope="col">Written</th>
                {canWrite && (
                  <th scope="col">
                    <span className="hidden">Write again</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {content.map((item) => (
                <tr key={item.id}>
                  <td>
                    <Link id={item.id} to={`/campaigns/${campaign.id}/content/${item.id}`}>
                      {item.title}
                    </Link>{" "}
                    {item.outdated && <Tag kind="warning">Older {list(item.outdated_by)}</Tag>}{" "}
                    {item.review === "approved" && <Tag>Approved</Tag>}{" "}
                    {item.simulated && <Tag>Simulated</Tag>}
                  </td>
                  <td>
                    {item.version} <span className="sub">{ORIGINS[item.origin]}</span>
                  </td>
                  <td>{moment(item.updated_at)}</td>
                  {canWrite && (
                    <td>
                      <Link
                        to={`/campaigns/${campaign.id}/plan?only=${encodeURIComponent(item.name)}`}
                        aria-describedby={item.id}
                      >
                        Write again
                      </Link>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          {campaign.brand?.name && <BrandLine campaign={campaign} brand={campaign.brand.name} />}
          <p className="exports">
            Download the brief and the newest version of every text:{" "}
            <a href={api.exportUrl(campaign.id, "md")} download>
              Markdown
            </a>
            ,{" "}
            <a href={api.exportUrl(campaign.id, "html")} download>
              HTML
            </a>{" "}
            or{" "}
            <a href={api.exportUrl(campaign.id, "json")} download>
              JSON
            </a>
            .
          </p>
        </>
      )}
    </>
  );
}

function RunPanel({ campaign, run }: { campaign: Campaign; run: Run }) {
  const store = useStoreCampaign();
  const [asking, setAsking] = useState(false);
  const resume = useMutation({ mutationFn: () => api.resume(campaign.id), onSuccess: store });
  const cancel = useMutation({ mutationFn: () => api.cancel(campaign.id), onSuccess: store });
  // What was taken over is not work of this run.
  const own = run.steps.filter((step) => !step.taken_from);
  const taken = run.steps.length - own.length;
  const done = own.filter((step) => step.status !== "pending" && step.status !== "running");
  const over = run.status === "completed" && !run.running;
  const usage = `${count(run.llm_calls, "model call")}, ${count(run.total_tokens, "token")}${
    run.usage_complete ? "" : " or more (the provider did not report all)"
  }`;

  return (
    <section className="run" aria-labelledby="run">
      <h2 id="run">
        <span role="status">
          <State mark={runMark(run.status)}>
            {over ? "Last run completed" : runLabel(run.status)}
            {run.running && run.steps.length > 0 && `: ${done.length} of ${own.length} steps`}
          </State>
        </span>
      </h2>
      <p className="hint">
        Started {moment(run.started_at)}. {usage}.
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
      {(run.can_resume || run.can_cancel) && (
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

function duration(seconds: number): string {
  if (seconds < 90) return count(Math.ceil(seconds), "second");
  if (seconds < 5400) return count(Math.ceil(seconds / 60), "minute");
  return count(Math.ceil(seconds / 3600), "hour");
}
