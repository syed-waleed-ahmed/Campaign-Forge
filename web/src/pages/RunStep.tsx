import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import { ApiError, isConflict } from "../api/client";
import {
  type Call,
  type Decision,
  type StepDetail,
  runs,
  useRunStep,
  useStoreRun,
} from "../api/runs";
import { focusFirst } from "../components/editor/form";
import { TextForm } from "../components/editor/TextForm";
import { Findings } from "../components/Findings";
import { LeaveGuard } from "../components/LeaveGuard";
import { Reading } from "../components/Reading";
import { ResultForm } from "../components/ResultForm";
import { RunLink } from "../components/RunLink";
import {
  Back,
  Confirm,
  Field,
  Loading,
  Notice,
  PageTitle,
  Problem,
  State,
  Tag,
  focusProblem,
} from "../components/ui";
import { FORMS } from "../lib/forms";
import { type Problems, findProblems, readProblems } from "../lib/limits";
import { useMay } from "../lib/may";
import { type Fields, type Json, isFields, withValue, withoutEmptyLines } from "../lib/result";
import { stepMark, took } from "../lib/runs";
import { count, moment } from "../lib/text";
import "./Runs.css";

const COMMENT_LIMIT = 500;

/** The result of a step for reading, and the decision about it while the run waits. */
export function RunStepPage() {
  const { id = "", stepId = "" } = useParams();
  const query = useRunStep(id, stepId);
  const detail = query.data;
  if (!detail) {
    if (query.isPending) return <Loading what="the result" />;
    if (query.error instanceof ApiError && query.error.status === 404) {
      return (
        <>
          <PageTitle>No result here</PageTitle>
          <p>
            The step has not finished, or the run was deleted. <Link to={`/runs/${id}`}>See the run</Link>
          </p>
        </>
      );
    }
    return (
      <Problem
        title="The result could not be loaded"
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }
  return <Result key={`${id}/${stepId}`} detail={detail} reload={() => void query.refetch()} />;
}

/** What a person writes instead of the result, and the result it started from. */
interface Draft {
  saved: Fields;
  data: Fields;
  limits: StepDetail["limits"];
}

function Result({ detail, reload }: { detail: StepDetail; reload: () => void }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const mayApprove = useMay("approve");
  const { step, run_id } = detail;
  const { label, mark } = stepMark(step);
  const text = step.result?.text;
  return (
    <>
      <div className="titleline">
        <Back to={`/runs/${run_id}`}>{`Run: ${detail.workflow}`}</Back>
        <PageTitle>{step.result?.title ?? step.name}</PageTitle>
      </div>
      <p className="sub">
        <State mark={mark}>
          {step.name}, {label}
        </State>{" "}
        {detail.simulated && <Tag>Simulated</Tag>}
      </p>
      {step.taken_from && (
        <Notice>
          This run did not write it. It comes from the <RunLink run={step.taken_from} />
          {step.edited && ", with your edits"}.
        </Notice>
      )}
      {text && detail.campaign && (
        <Notice
          actions={
            <Link to={`/campaigns/${detail.campaign.id}/content/${text.id}`}>Open the text</Link>
          }
        >
          This is version {text.version} of a text of the campaign {detail.campaign.name}. Edit it
          there.
        </Notice>
      )}
      {step.status === "waiting_for_approval" && !mayApprove && (
        <Notice kind="warning" title="This step waits for an approver">
          You can read the result. An approver or an owner decides whether the run goes on with it.
        </Notice>
      )}
      {step.status === "waiting_for_approval" && mayApprove && !detail.can_decide && !draft && (
        <Notice kind="warning" title="This step waits for your approval">
          You can decide when the steps that run beside it have finished.
        </Notice>
      )}
      <h2 className="hidden">Result</h2>
      {/* A draft stays, even if somebody else has decided meanwhile. */}
      {(mayApprove && detail.can_decide) || draft ? (
        <Decide detail={detail} draft={draft} setDraft={setDraft} reload={reload} />
      ) : (
        <div className="panel">
          <Reading html={detail.html} lang={detail.language ?? undefined} />
        </div>
      )}
      <Findings claims={detail.claims} sources={detail.sources} />
      {detail.review_html && (
        <section aria-labelledby="review">
          <h2 id="review">Review</h2>
          <div className="panel">
            <Reading html={detail.review_html} />
          </div>
        </section>
      )}
      {step.notes.length > 0 && (
        <details>
          <summary>{count(step.notes.length, "note")} of the step</summary>
          <ul>
            {step.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </details>
      )}
      {detail.calls.length > 0 && <Calls calls={detail.calls} />}
    </>
  );
}

/** The result with its form, and what a person can do about it. */
function Decide({
  detail,
  draft,
  setDraft,
  reload,
}: {
  detail: StepDetail;
  draft: Draft | null;
  setDraft: (draft: Draft | null) => void;
  reload: () => void;
}) {
  const store = useStoreRun();
  const form = useRef<HTMLFormElement>(null);
  const [comment, setComment] = useState("");
  const [problems, setProblems] = useState<Problems>({});
  const [tried, setTried] = useState(false);
  const [asking, setAsking] = useState<"reject" | "drop" | null>(null);
  const changed = draft !== null && draft.data !== draft.saved;
  const decide = useMutation({
    mutationFn: (decision: Decision) => runs.decide(detail.run_id, detail.step.id, decision),
    onSuccess: store,
    onError: (error) => {
      if (error instanceof ApiError && error.status === 422) {
        setProblems(readProblems(error.details));
      }
    },
  });
  useEffect(() => {
    if (decide.isError) focusProblem(form.current);
  }, [decide.isError]);

  const editing = draft !== null;
  useEffect(() => {
    // The form is above the button that opened it.
    if (editing) form.current?.querySelector<HTMLElement>("input, textarea")?.focus();
  }, [editing]);

  // The run goes on, or has ended: its page says so.
  if (decide.isSuccess) return <Navigate to={`/runs/${detail.run_id}`} />;

  const blocked =
    decide.isPending || !detail.can_decide || comment.trim().length > COMMENT_LIMIT;
  const parts = FORMS[detail.step.result?.kind ?? ""];
  const approve = () => {
    const wrong = parts && draft?.limits ? Object.keys(findProblems(draft.data, draft.limits)) : [];
    if (wrong.length > 0) {
      setTried(true);
      focusFirst(wrong);
      return;
    }
    const data = changed ? withoutEmptyLines(draft.data) : undefined;
    setProblems({});
    decide.mutate({
      approve: true,
      comment: comment.trim(),
      ...(isFields(data) && { data }),
    });
  };
  const change = (data: Json | undefined, place: string) => {
    if (draft && isFields(data)) setDraft({ ...draft, data });
    // What the server said is about the text as it was.
    setProblems((current) =>
      Object.fromEntries(
        Object.entries(current).filter(([at]) => at !== place && !at.startsWith(`${place}.`)),
      ),
    );
  };
  const drop = () => {
    setAsking(null);
    setDraft(null);
    setTried(false);
    setProblems({});
    decide.reset();
  };

  return (
    <form
      ref={form}
      onSubmit={(event) => {
        event.preventDefault();
        if (!blocked) approve();
      }}
    >
      {draft?.limits && parts ? (
        <TextForm
          parts={parts}
          limits={draft.limits}
          lang={detail.language ?? undefined}
          saved={draft.saved}
          data={draft.data}
          problems={problems}
          tried={tried}
          onChange={(data, place) => change(data as Fields, place)}
        />
      ) : draft ? (
        <ResultForm
          saved={draft.saved}
          value={draft.data}
          problems={problems}
          onChange={(path, value) => change(withValue(draft.data, path, value), path.join("."))}
        />
      ) : (
        <div className="panel">
          <Reading html={detail.html} lang={detail.language ?? undefined} />
        </div>
      )}
      {detail.can_decide ? (
        decide.error && <Refusal error={decide.error} reload={reload} />
      ) : (
        <Notice kind="warning" title="This result does not wait any more">
          It was decided in the meantime. Copy what you need from your changes.
        </Notice>
      )}
      <div className="savebar">
        <Field
          label="Comment (optional)"
          value={comment}
          onText={setComment}
          max={COMMENT_LIMIT}
        />
        <button type="submit" className="primary" disabled={blocked}>
          {changed ? "Approve with your changes" : "Approve"}
        </button>
        {draft ? (
          <button
            type="button"
            disabled={decide.isPending}
            onClick={() => (changed ? setAsking("drop") : drop())}
          >
            Stop editing
          </button>
        ) : (
          <button
            type="button"
            disabled={decide.isPending}
            onClick={() => {
              const saved = detail.data as Fields;
              setDraft({ saved, data: saved, limits: detail.limits });
            }}
          >
            Edit
          </button>
        )}
        <button type="button" disabled={blocked} onClick={() => setAsking("reject")}>
          Reject
        </button>
      </div>
      <LeaveGuard active={changed}>Your changes to this result are not saved.</LeaveGuard>
      {asking === "drop" && (
        <Confirm
          title="Drop your changes?"
          confirm="Drop them"
          cancel="Keep editing"
          onCancel={() => setAsking(null)}
          onConfirm={drop}
        >
          The result goes back to what the step wrote.
        </Confirm>
      )}
      {asking === "reject" && (
        <Confirm
          title="Reject this result?"
          confirm="Reject and cancel the run"
          cancel="Keep waiting"
          onCancel={() => setAsking(null)}
          onConfirm={() => {
            setAsking(null);
            decide.mutate({ approve: false, comment: comment.trim() });
          }}
        >
          {changed ? "The run is cancelled and your changes are lost. " : "The run is cancelled. "}
          The results of finished steps stay.
        </Confirm>
      )}
    </form>
  );
}

function Refusal({ error, reload }: { error: Error; reload: () => void }) {
  if (isConflict(error)) {
    return (
      <Notice
        kind="error"
        title="The run no longer waits for this"
        actions={
          <button type="button" onClick={reload}>
            Load it again
          </button>
        }
      >
        {error.message}
      </Notice>
    );
  }
  return <Problem title="Nothing was approved, the run still waits" error={error} />;
}

function Calls({ calls }: { calls: Call[] }) {
  return (
    <details>
      <summary>{count(calls.length, "model call")}</summary>
      <table className="model-calls">
        <caption className="hidden">Model calls of this step</caption>
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col" className="number">
              Time
            </th>
            <th scope="col" className="number">
              Tokens in
            </th>
            <th scope="col" className="number">
              Tokens out
            </th>
            <th scope="col" className="number">
              Retries
            </th>
          </tr>
        </thead>
        <tbody>
          {calls.map((call) => (
            <tr key={call.at}>
              <td>
                {call.provider}/{call.model}
                <span className="sub">
                  {" "}
                  {call.agent}, {moment(call.at)}
                </span>
              </td>
              <td className="number">{took(call.seconds)}</td>
              <td className="number">{call.input_tokens}</td>
              <td className="number">
                {call.output_tokens}
                {!call.usage_complete && " or more"}
              </td>
              <td className="number">{call.retries}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
