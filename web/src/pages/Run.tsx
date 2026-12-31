import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError } from "../api/client";
import {
  type RunDetail,
  type RunStep,
  runs,
  useForgetRun,
  useRun,
  useStoreRun,
} from "../api/runs";
import { RunLink } from "../components/RunLink";
import { Back, Confirm, Loading, Notice, PageTitle, Problem, State, Tag } from "../components/ui";
import { useMay } from "../lib/may";
import { progress, runState, stepMark, tokens, took, usage } from "../lib/runs";
import { count, moment, runMark } from "../lib/text";
import "./Runs.css";

const NUMBER = new Intl.NumberFormat("en");
/** A longer error starts closed. */
const LONG = 300;

export function RunPage() {
  const { id = "" } = useParams();
  const query = useRun(id);
  const run = query.data;
  if (!run) {
    if (query.isPending) return <Loading what="the run" />;
    if (query.error instanceof ApiError && query.error.status === 404) return <NoRun />;
    return (
      <Problem
        title="The run could not be loaded"
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }
  return (
    <>
      <div className="titleline">
        <Back to="/runs">All runs</Back>
        <PageTitle>{run.workflow ? `Run: ${run.workflow}` : "Run"}</PageTitle>
      </div>
      <p className="sub">
        {run.id}
        {run.campaign && (
          <>
            {" of the campaign "}
            <Link to={`/campaigns/${run.campaign.id}/content`}>{run.campaign.name}</Link>
          </>
        )}{" "}
        {run.simulated && <Tag>Simulated</Tag>}
      </p>
      {query.error && (
        <Notice kind="warning" title="This page may be out of date">
          {query.error.message}
        </Notice>
      )}
      <Overview key={run.id} run={run} />
      {run.steps.length > 0 && <Steps run={run} />}
    </>
  );
}

function NoRun() {
  return (
    <>
      <PageTitle>Run not found</PageTitle>
      <p>
        It was deleted, or it belongs to another account. <Link to="/runs">See all runs</Link>
      </p>
    </>
  );
}

/** How far the run is, what it used, and what can be done with it. */
function Overview({ run }: { run: RunDetail }) {
  const store = useStoreRun();
  const forget = useForgetRun();
  const navigate = useNavigate();
  const mayEdit = useMay("edit");
  // The record of a campaign's run goes with the campaign, so there is nothing to offer for it.
  const canDelete = useMay("delete") && run.can_delete;
  const [asking, setAsking] = useState<"cancel" | "resume" | "delete" | null>(null);
  const change = useMutation({
    mutationFn: (action: "pause" | "resume" | "cancel") => runs.change(run.id, action),
    onSuccess: store,
  });
  const remove = useMutation({
    mutationFn: () => runs.remove(run.id),
    onSuccess: () => {
      forget(run.id);
      void navigate("/runs");
    },
  });
  const busy = change.isPending || remove.isPending;
  // No campaign started it, so the command line may be at work on it.
  const unsure = run.status === "interrupted" && !run.campaign;
  const confirmed = (action: "resume" | "cancel") => {
    setAsking(null);
    change.mutate(action);
  };

  return (
    <section className="run panel" aria-labelledby="run">
      <h2 id="run">
        <span role="status">
          <State mark={runMark(run.status)}>
            {run.pausing ? "Pausing" : runState(run)}
            {run.steps.length > 0 && `: ${progress(run)}`}
          </State>
        </span>
      </h2>
      <Figures run={run} />
      <Situation run={run} unsure={unsure} />
      {change.error && <Problem title="The run was not changed" error={change.error} />}
      {remove.error && <Problem title="The record was not deleted" error={remove.error} />}
      {((mayEdit && (run.can_pause || run.can_resume || run.can_cancel)) || canDelete) && (
        <div className="actions">
          {mayEdit && run.can_resume && (
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={() => (unsure ? setAsking("resume") : change.mutate("resume"))}
            >
              Resume
            </button>
          )}
          {mayEdit && run.can_pause && (
            <button type="button" disabled={busy} onClick={() => change.mutate("pause")}>
              Pause
            </button>
          )}
          {mayEdit && run.can_cancel && (
            <button type="button" disabled={busy} onClick={() => setAsking("cancel")}>
              Cancel the run
            </button>
          )}
          {canDelete && (
            <button type="button" disabled={busy} onClick={() => setAsking("delete")}>
              Delete the record...
            </button>
          )}
        </div>
      )}
      {asking === "delete" && (
        <Confirm
          title="Delete the record of this run?"
          confirm="Delete for good"
          cancel="Keep it"
          onCancel={() => setAsking(null)}
          onConfirm={() => {
            setAsking(null);
            remove.mutate();
          }}
        >
          Its results and its numbers go with it, and it leaves the list of runs. This cannot be
          undone.
          {run.can_resume && " The run cannot be resumed after that."}
          {unsure && " If the command line still works on it, it saves the record again."}
        </Confirm>
      )}
      {asking === "cancel" && (
        <Confirm
          title="Cancel this run?"
          confirm="Cancel the run"
          cancel="Let it go on"
          onCancel={() => setAsking(null)}
          onConfirm={() => confirmed("cancel")}
        >
          It cannot be resumed after that. The results of finished steps stay.
        </Confirm>
      )}
      {asking === "resume" && (
        <Confirm
          title="Is another program working on this run?"
          confirm="No, resume it here"
          cancel="Leave it"
          onCancel={() => setAsking(null)}
          onConfirm={() => confirmed("resume")}
        >
          No server executes it, but the command line may. If two programs work on one run, they
          repeat its steps and overwrite each other.
        </Confirm>
      )}
    </section>
  );
}

function Figures({ run }: { run: RunDetail }) {
  const { limits } = run;
  const more = run.usage_complete ? "" : " or more";
  return (
    <dl className="figures">
      {run.created_at && (
        <div>
          <dt>Started</dt>
          <dd>{moment(run.created_at)}</dd>
        </div>
      )}
      {run.updated_at && (
        <div>
          <dt>Last change</dt>
          <dd>{moment(run.updated_at)}</dd>
        </div>
      )}
      <div>
        <dt>Model calls</dt>
        <dd>{NUMBER.format(run.llm_calls)}</dd>
      </div>
      <div>
        <dt>Tokens</dt>
        <dd>
          {NUMBER.format(run.input_tokens)} in, {NUMBER.format(run.output_tokens)} out{more}
        </dd>
      </div>
      {limits && (
        <div>
          <dt>Limit, for each start or resume</dt>
          <dd>
            {count(limits.max_llm_calls, "call")}, {count(limits.max_total_tokens, "token")},{" "}
            {took(limits.max_wall_seconds)}
          </dd>
        </div>
      )}
    </dl>
  );
}

/** Why the run is not going on, and what helps. */
function Situation({ run, unsure }: { run: RunDetail; unsure: boolean }) {
  const mayApprove = useMay("approve");
  if (run.elsewhere) {
    return <p className="hint">Another server executes this run. Pause or cancel it there.</p>;
  }
  if (run.pausing) return <p className="hint">It pauses when the steps that are running end.</p>;
  const waiting = run.steps.filter((step) => step.status === "waiting_for_approval");
  if (waiting.length > 0) {
    return waiting.map((step) => (
      <Notice
        key={step.id}
        kind="warning"
        title={`${step.name} waits for ${mayApprove ? "your approval" : "an approver"}`}
        actions={
          <Link className="button primary" to={`/runs/${run.id}/steps/${step.id}`}>
            {mayApprove ? "Read and decide" : "Read it"}
          </Link>
        }
      >
        {step.detail}
      </Notice>
    ));
  }
  if (run.running || run.status === "completed" || run.status === "cancelled") {
    return run.reason ? <p className="hint">{run.reason}</p> : null;
  }
  const text = run.error ?? run.reason;
  return (
    <Notice kind={run.status === "failed" ? "error" : "warning"}>
      {text && <LongText text={text} />}
      <p>
        {unsure && "No server executes this run. Another program may, or it has ended."}
        {run.status === "interrupted" && !unsure && "The server stopped during this run."}
        {run.resume_after !== null &&
          ` The provider asks to wait ${took(Math.ceil(run.resume_after))}.`}
        {run.can_resume && " Resuming goes on after the last finished step."}
      </p>
    </Notice>
  );
}

function Steps({ run }: { run: RunDetail }) {
  return (
    <>
      {run.events_cut && (
        <Notice>
          The record keeps the last events only, so the calls and tokens of the first steps are too
          low. The totals above are right.
        </Notice>
      )}
      <table className="run-steps">
        <caption className="hidden">Steps of the run</caption>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col">State</th>
            <th scope="col">Result</th>
            <th scope="col" className="number">
              Time
            </th>
            <th scope="col" className="number wide">
              Calls
            </th>
            <th scope="col" className="number wide">
              Tokens
            </th>
            <th scope="col" className="number wide">
              Retries
            </th>
            <th scope="col" className="wide">
              Model
            </th>
          </tr>
        </thead>
        <tbody>
          {run.steps.map((step) => (
            <StepRows key={step.id} run={run} step={step} />
          ))}
        </tbody>
      </table>
    </>
  );
}

function StepRows({ run, step }: { run: RunDetail; step: RunStep }) {
  const { label, mark } = stepMark(step);
  const text = step.result?.text;
  const used = usage(step);
  // What waits is said above the table, and the state says what was taken over.
  const said = step.status === "waiting_for_approval" || step.taken_from !== null;
  const detail = said ? null : step.detail;
  // The page of a result has its notes too.
  const notes = step.result ? [] : step.notes;
  const more = step.error ?? detail ?? step.fallback_from ?? notes[0];
  return (
    <>
      <tr>
        <th scope="row">
          {step.name}
          {used && <span className="sub narrow">{used}</span>}
        </th>
        <td>
          <State mark={mark}>{label}</State>
          {step.attempts > 1 && <span className="sub">attempt {step.attempts}</span>}
          {step.taken_from && (
            <span className="sub">
              {step.edited && "with your edits, "}from the <RunLink run={step.taken_from} />
            </span>
          )}
        </td>
        <td>
          {step.result && (
            <Link to={`/runs/${run.id}/steps/${step.id}`}>{step.result.title}</Link>
          )}
          {text && run.campaign && (
            <span className="sub">
              <Link to={`/campaigns/${run.campaign.id}/content/${text.id}`}>
                Campaign text, version {text.version}
              </Link>
            </span>
          )}
          {step.review_score !== null && (
            <span className="sub">
              review {step.review_score.toFixed(2)}
              {step.revisions > 0 && `, ${count(step.revisions, "revision")}`}
            </span>
          )}
        </td>
        <td className="number">{step.seconds !== null && took(step.seconds)}</td>
        <td className="number wide">{step.calls > 0 && NUMBER.format(step.calls)}</td>
        <td className="number wide">
          {step.calls > 0 && NUMBER.format(tokens(step))}
          {!step.usage_complete && <span className="sub">or more</span>}
        </td>
        <td className="number wide">{step.calls > 0 && step.retries}</td>
        <td className="wide">
          {step.models.map((model) => (
            <span key={model} className="sub">
              {model}
            </span>
          ))}
        </td>
      </tr>
      {more && (
        <tr className="more">
          <td colSpan={8}>
            {step.error && (
              <div className="error">
                <LongText text={step.error} />
              </div>
            )}
            {detail && <p className="sub">{detail}</p>}
            {step.fallback_from && (
              <p className="sub">{step.fallback_from} did not answer, so another provider did.</p>
            )}
            {notes.map((note, index) => (
              <p key={index} className="sub">
                {note}
              </p>
            ))}
          </td>
        </tr>
      )}
    </>
  );
}

/** An error of a provider can be a page of its own. Its first line says what it is about. */
function LongText({ text }: { text: string }) {
  if (text.length <= LONG && !text.includes("\n")) return <p>{text}</p>;
  const first = text.split("\n", 1)[0] ?? "";
  return (
    <details className="long">
      <summary>{first.length > LONG ? `${first.slice(0, LONG)}...` : first}</summary>
      <pre>{text}</pre>
    </details>
  );
}
