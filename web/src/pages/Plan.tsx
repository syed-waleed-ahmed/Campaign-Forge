import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  type Campaign,
  type Extent,
  type Plan as PlanData,
  type PlanStep,
  api,
  isConflict,
} from "../api/client";
import { keys, usePlan, useStoreCampaign } from "../api/queries";
import { Loading, Notice, Problem } from "../components/ui";
import { useMay } from "../lib/may";
import { blocksNewRun, capital, count, list, moment, runLabel, words } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./Plan.css";

export function Plan() {
  const campaign = useCurrentCampaign();
  const mayEdit = useMay("edit");
  const [params, setParams] = useSearchParams();
  const extent: Extent = { fresh: params.has("fresh"), only: params.get("only") };

  if (campaign.missing.length > 0) {
    return (
      <div className="empty">
        <h2>The brief is not complete</h2>
        <p>
          Still missing: {list(campaign.missing.map(words))}. Which steps the plan needs depends on
          them.
        </p>
        <Link className="button primary" to={`/campaigns/${campaign.id}/brief`}>
          {mayEdit ? "Complete the brief" : "See the brief"}
        </Link>
      </div>
    );
  }
  if (campaign.brand?.name === null) {
    return (
      <div className="empty">
        <h2>The brand of this campaign was deleted</h2>
        <p>The plan is made again when the brief has another one, or none.</p>
        <Link className="button primary" to={`/campaigns/${campaign.id}/brief`}>
          Open the brief
        </Link>
      </div>
    );
  }
  return (
    <>
      {mayEdit && campaign.run && (
        <Choice
          campaign={campaign}
          extent={extent}
          onChange={({ fresh, only }) => {
            setParams(fresh ? { fresh: "" } : only === null ? {} : { only }, { replace: true });
          }}
        />
      )}
      <Proposal campaign={campaign} extent={extent} />
    </>
  );
}

/** What the next run is for. Without a choice, only what is out of date. */
function Choice({
  campaign,
  extent,
  onChange,
}: {
  campaign: Campaign;
  extent: Extent;
  onChange: (extent: Extent) => void;
}) {
  const id = useId();
  return (
    <div className="field extent">
      <label htmlFor={id}>What to write</label>
      <select
        id={id}
        value={extent.fresh ? "fresh" : extent.only === null ? "" : `only:${extent.only}`}
        onChange={({ target: { value } }) =>
          onChange({
            fresh: value === "fresh",
            only: value.startsWith("only:") ? value.slice("only:".length) : null,
          })
        }
      >
        <option value="">Only what is out of date</option>
        {campaign.content.map((text) => (
          <option key={text.name} value={`only:${text.name}`}>
            {text.title} again
          </option>
        ))}
        <option value="fresh">Everything again</option>
      </select>
    </div>
  );
}

function Proposal({ campaign, extent }: { campaign: Campaign; extent: Extent }) {
  const client = useQueryClient();
  const plan = usePlan(campaign.id, campaign.revision, extent, true);
  const navigate = useNavigate();
  const mayEdit = useMay("edit");
  const store = useStoreCampaign();
  const skip = useMutation({
    mutationFn: (skip_steps: string[]) =>
      api.update(campaign.id, { revision: campaign.revision, skip_steps }),
    onSuccess: store,
  });
  const generate = useMutation({
    mutationFn: ({ plan, extent }: { plan: PlanData; extent: Extent }) =>
      api.generate(campaign.id, {
        revision: plan.revision,
        expected_calls: plan.expected_calls,
        ...extent,
      }),
    onSuccess: async (started) => {
      store(started);
      await navigate(`/campaigns/${campaign.id}/content`);
    },
    onError: (error) => {
      // The plan on the screen is not the current one. The message says what changed.
      if (isConflict(error)) {
        void client.invalidateQueries({ queryKey: keys.campaign(campaign.id) });
      }
    },
  });

  if (plan.error) {
    return (
      <Problem
        title="The plan could not be made"
        error={plan.error}
        retry={() => void plan.refetch()}
      />
    );
  }
  if (!plan.data) return <Loading what="the plan" />;

  const asked = generate.variables?.extent;
  const refused = asked?.fresh === extent.fresh && asked.only === extent.only && generate.error && (
    <Problem title="The run did not start" error={generate.error} />
  );
  const current = plan.data.revision === campaign.revision && !plan.isPlaceholderData;
  const toggle = (id: string, include: boolean) =>
    skip.mutate(
      include
        ? campaign.skip_steps.filter((step) => step !== id)
        : [...campaign.skip_steps, id],
    );
  // One run did it all, as a rule. Then its date is said once and not at every step.
  const runs = new Map(plan.data.steps.map((s) => [s.taken_from?.id, s.taken_from?.started_at]));
  runs.delete(undefined);
  const [only] = runs.values();
  return (
    <>
      <Outcome plan={plan.data} />
      {plan.data.channel_note && <p className="hint">{plan.data.channel_note}</p>}
      {only && runs.size === 1 && (
        <p className="hint">Steps marked as taken over were done in the run of {moment(only)}.</p>
      )}
      <table className="plan">
        <caption className="hidden">Steps of the plan</caption>
        <thead>
          <tr>
            <th scope="col">Step</th>
            <th scope="col">What it does</th>
            <th scope="col">In this run</th>
          </tr>
        </thead>
        <tbody>
          {plan.data.steps.map((step) => (
            <tr
              key={step.id}
              className={step.status === "runs" || step.status === "taken_over" ? undefined : "off"}
            >
              <th scope="row">{step.name}</th>
              <td>{step.description}</td>
              <td>
                <Part step={step} dated={runs.size > 1} />
                {!mayEdit && step.status === "skipped" && "Left out"}
                {mayEdit && canSkip(step) && (
                  <label className="choice">
                    <input
                      type="checkbox"
                      checked={step.status !== "skipped"}
                      disabled={skip.isPending || !current}
                      onChange={(event) => toggle(step.id, event.target.checked)}
                    />
                    Include<span className="hidden"> {step.name}</span>
                  </label>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {skip.error && <Problem title="The step was not changed" error={skip.error} />}
      {plan.data.up_to_date ? (
        refused
      ) : (
        <Approval
          campaign={campaign}
          plan={plan.data}
          refused={refused}
          starting={generate.isPending}
          ready={current && !generate.isPending && !skip.isPending}
          onApprove={() => generate.mutate({ plan: plan.data, extent })}
        />
      )}
    </>
  );
}

function canSkip(step: PlanStep): boolean {
  return step.optional && ["runs", "taken_over", "skipped"].includes(step.status);
}

/** What a step does in this run, in words. */
function Part({ step, dated }: { step: PlanStep; dated: boolean }) {
  switch (step.status) {
    case "runs":
      return <p>Runs</p>;
    case "taken_over":
      return (
        <p className="taken">
          Taken over{step.edited && ", with your edits"}
          {dated && step.taken_from && (
            <span className="sub"> from {moment(step.taken_from.started_at)}</span>
          )}
        </p>
      );
    case "not_needed":
      return "Not needed for this campaign";
    case "left_out":
      return "Not part of this run";
    case "skipped":
      return null;
  }
}

/** What happens to the texts. */
function Outcome({ plan }: { plan: PlanData }) {
  const titles = (change: PlanData["deliverables"][number]["change"]) =>
    capital(
      list(plan.deliverables.filter((t) => t.change === change).map((t) => t.title.toLowerCase())),
    );
  if (plan.up_to_date) {
    return (
      <Notice title="Nothing to write">
        Every text is up to date. You can still have one text or everything written again.
      </Notice>
    );
  }
  if (plan.deliverables.every((text) => text.change === "kept")) {
    return (
      <p className="lead">
        Every text is up to date. This run only renews the checks and the report.
      </p>
    );
  }
  const rows: [string, string, ReactNode][] = [
    ["Writes", titles("written"), null],
    ["Brings back", titles("returns"), ". An earlier version is right again."],
    ["Keeps", titles("kept"), null],
  ];
  return (
    <dl className="outcome">
      {rows
        .filter(([, texts]) => texts !== "")
        .map(([label, texts, note]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {texts}
              {note}
            </dd>
          </div>
        ))}
    </dl>
  );
}

function Approval({
  campaign,
  plan,
  refused,
  starting,
  ready,
  onApprove,
}: {
  campaign: Campaign;
  plan: PlanData;
  /** Why the last try did not start. */
  refused: ReactNode;
  starting: boolean;
  ready: boolean;
  onApprove: () => void;
}) {
  const { expected_calls, all_calls, max_calls } = plan;
  const mayEdit = useMay("edit");
  const replaced = plan.deliverables.filter((text) => text.change === "written" && text.edited);
  return (
    <section className="signoff panel" aria-labelledby="approve">
      <h2 id="approve">Approve</h2>
      <dl>
        {campaign.brand && (
          <>
            <dt>Brand</dt>
            <dd>{campaign.brand.name}</dd>
          </>
        )}
        <dt>Model calls</dt>
        <dd>
          {expected_calls === 0 ? (
            "None"
          ) : (
            <>
              {expected_calls}
              {expected_calls < all_calls && ` of ${all_calls}`} if no text needs a second try. The
              run pauses at {max_calls}.
            </>
          )}
        </dd>
        <dt>Answered by</dt>
        <dd>
          {plan.simulated
            ? "The offline demo. No model is called and nothing leaves this server."
            : plan.provider}
        </dd>
        {plan.data_use_notice && (
          <>
            <dt>Your data</dt>
            <dd>{plan.data_use_notice}</dd>
          </>
        )}
        {campaign.content.length > 0 && (
          <>
            <dt>Existing texts</dt>
            <dd>
              A text that is written gets a new version. The versions you have, edits too, are kept.
              {replaced.length > 0 &&
                ` The new version of the ${list(replaced.map((t) => t.title.toLowerCase()))} will not have your edits.`}
            </dd>
          </>
        )}
      </dl>
      {refused}
      {!mayEdit ? (
        <p className="hint">An editor can approve the plan and start the run.</p>
      ) : blocksNewRun(campaign.run) && campaign.run ? (
        <Notice title={`The last run is ${runLabel(campaign.run.status).toLowerCase()}`}>
          It has to finish, or you <Link to={`/campaigns/${campaign.id}/content`}>cancel it</Link>, before
          another one can start.
        </Notice>
      ) : (
        <button type="button" className="primary" disabled={!ready} onClick={onApprove}>
          {starting
            ? "Starting..."
            : expected_calls === 0
              ? "Approve and bring back"
              : `Approve and generate (${count(expected_calls, "call")})`}
        </button>
      )}
    </section>
  );
}
