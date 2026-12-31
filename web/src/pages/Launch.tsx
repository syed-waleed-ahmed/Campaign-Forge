import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Campaign } from "../api/client";
import { useRefresh } from "../api/facts";
import {
  type CampaignStatus,
  type LaunchCheck,
  type LaunchRule,
  launchApi,
  useLaunchCheck,
  useStoreLaunchCheck,
} from "../api/launch";
import { REASON_LIMIT } from "../api/limits";
import { STATUSES } from "../components/CampaignStatus";
import { DatesForm } from "../components/DatesForm";
import { Field, Loading, Notice, Problem, State, focusProblem } from "../components/ui";
import { labelIn } from "../lib/forms";
import { useMay } from "../lib/may";
import { weekdayText } from "../lib/metrics";
import { useNews } from "../lib/news";
import { addressOf } from "../lib/places";
import { type Mark, count, moment } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./launch.css";

/** What is still open before a campaign goes live, and the change of its status. */
export function Launch() {
  const campaign = useCurrentCampaign();
  const mayEdit = useMay("edit");
  const query = useLaunchCheck(campaign.id);
  const { heading, news, tell } = useNews();
  const check = query.data;
  return (
    <>
      <h2 ref={heading} tabIndex={-1}>
        Launch check
      </h2>
      <p className="lead">
        What code finds in the newest version of your texts. Read them yourself too: it does not
        see whether a sentence is true or good.
      </p>
      <p className="saveline" role="status">
        {news}
      </p>
      {query.isPending && <Loading what="the launch check" />}
      {query.error && (
        <Problem
          title="The launch check could not be loaded"
          error={query.error}
          retry={() => void query.refetch()}
        />
      )}
      {check?.digest === null && <NoTexts campaign={campaign} />}
      {check?.digest && (
        <div className="launch">
          <Rules campaign={campaign} check={check} />
          <div>
            {mayEdit ? <DatesForm campaign={campaign} tell={tell} /> : <Dates campaign={campaign} />}
            <Status key={check.status} campaign={campaign.id} check={check} tell={tell} />
          </div>
        </div>
      )}
    </>
  );
}

function Dates({ campaign: { dates } }: { campaign: Campaign }) {
  return (
    <section className="panel" aria-labelledby="dates">
      <h2 id="dates">Campaign dates</h2>
      <dl>
        <dt>First day</dt>
        <dd>{dates.start ? weekdayText(dates.start) : "Not decided"}</dd>
        <dt>Last day</dt>
        <dd>{dates.end ? weekdayText(dates.end) : "Not decided"}</dd>
      </dl>
    </section>
  );
}

function NoTexts({ campaign }: { campaign: Campaign }) {
  return (
    <div className="empty">
      <h3>There is nothing to check yet</h3>
      <p>The check reads the texts of the campaign, and there are none.</p>
      <Link className="button primary" to={`/campaigns/${campaign.id}/plan`}>
        Open the plan
      </Link>
    </div>
  );
}

const RESULTS: Record<LaunchRule["status"], Mark> = {
  passed: "done",
  findings: "warning",
  not_checked: "skipped",
};

function Rules({ campaign, check }: { campaign: Campaign; check: LaunchCheck }) {
  return (
    <section className="check panel" aria-labelledby="rules">
      <h2 id="rules">
        {check.open_points > 0 ? count(check.open_points, "open point") : "No open points"}
      </h2>
      <ul className="rules">
        {check.rules.map((rule) => (
          <li key={rule.id}>
            <h3>
              <State mark={RESULTS[rule.status]}>
                <span>
                  {rule.name} <span className="sub">{result(rule)}</span>
                </span>
              </State>
            </h3>
            {rule.unchecked && rule.status === "not_checked" && (
              <p className="sub">{rule.unchecked}</p>
            )}
            {rule.findings.length > 0 && (
              <ul>
                {rule.findings.map((found, number) => (
                  <li key={number}>
                    {/* The page of the text opens at the field. */}
                    <Link to={addressOf(campaign.id, found.content_id, found.path)}>
                      {found.title}
                      {found.path && `: ${labelIn(campaign, found.content_id, found.path)}`}
                    </Link>{" "}
                    {found.quote && (
                      <>
                        <q>{found.quote}</q>{" "}
                      </>
                    )}
                    {found.message}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function result(rule: LaunchRule): string {
  if (rule.status === "passed") return "passed";
  return rule.status === "findings" ? `${rule.findings.length} open` : "not checked";
}

const TITLES: Record<CampaignStatus, string> = {
  draft: "Go live",
  planned: "Go live",
  active: "This campaign is active",
  completed: "This campaign is completed",
};

function Status({
  campaign,
  check,
  tell,
}: {
  campaign: string;
  check: LaunchCheck;
  tell: (news: string) => void;
}) {
  const store = useStoreLaunchCheck(campaign);
  const refresh = useRefresh(campaign);
  const form = useRef<HTMLFormElement>(null);
  const [reason, setReason] = useState("");
  const [checked, setChecked] = useState(false);
  const [attempts, setAttempts] = useState(0);
  useEffect(() => {
    if (attempts > 0) focusProblem(form.current);
  }, [attempts]);
  const change = useMutation({
    mutationFn: (status: CampaignStatus) =>
      launchApi.change(campaign, {
        status,
        revision: check.revision,
        reason: status === "active" ? reason : "",
        check: status === "active" ? check.digest : null,
      }),
    onSuccess: (next) => {
      store(next);
      tell(`The campaign is ${STATUSES[next.status].name.toLowerCase()} now.`);
    },
    // Whatever it was, the check on the page may be out of date.
    onError: refresh,
  });

  const open = check.open_points;
  const mayApprove = useMay("approve");
  const canGoLive = mayApprove && check.next.includes("active");
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (change.isPending) return;
    setChecked(true);
    if ((open > 0 && !reason.trim()) || reason.length > REASON_LIMIT) setAttempts(attempts + 1);
    else change.mutate("active");
  };
  return (
    <section className="signoff panel" aria-labelledby="status">
      <h2 id="status">{TITLES[check.status]}</h2>
      <LastChange check={check} />
      {!mayApprove && <p className="hint">Only an approver can change this.</p>}
      {change.error && <Problem title="The status was not changed" error={change.error} />}
      {canGoLive && check.blocked && <Notice kind="warning">{check.blocked}</Notice>}
      {canGoLive && !check.blocked && (
        <form ref={form} onSubmit={submit} noValidate>
          <p className="hint">
            This marks the campaign as active. Nothing is sent or published from here.
          </p>
          {open > 0 && (
            <Field
              label={`Why do you go live with ${count(open, "open point")}?`}
              hint="Your answer is kept with the campaign."
              rows={2}
              value={reason}
              onText={setReason}
              max={REASON_LIMIT}
              error={checked && !reason.trim() ? "Give a reason, or close the points" : undefined}
              required
            />
          )}
          <button type="submit" className="primary" disabled={change.isPending}>
            {check.status === "completed" ? "Make it active again" : "Go live"}
          </button>
        </form>
      )}
      {mayApprove && check.status === "active" && (
        <div className="actions">
          <button
            type="button"
            className="primary"
            disabled={change.isPending}
            onClick={() => change.mutate("completed")}
          >
            Complete the campaign
          </button>
          <button
            type="button"
            disabled={change.isPending}
            onClick={() => change.mutate("planned")}
          >
            Set it back to planned
          </button>
        </div>
      )}
    </section>
  );
}

/** Since when the campaign is live or over, and what was open then. */
function LastChange({ check }: { check: LaunchCheck }) {
  const last = check.last_change;
  if (!last || check.status === "planned") return null;
  const open = last.open_points ?? 0;
  return (
    <div>
      <p>
        Since {moment(last.at)}
        {last.person && `, set by ${last.person}`}
        {open > 0 && `, with ${count(open, "open point")}`}.
      </p>
      {last.note && (
        <p>
          Reason: <q>{last.note}</q>
        </p>
      )}
    </div>
  );
}
