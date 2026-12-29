import { useMutation } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { api } from "../api/client";
import { usePlan, useStoreCampaign } from "../api/queries";
import { Loading, Notice, Problem } from "../components/ui";
import { blocksNewRun, count, list, runLabel, words } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";

export function Plan() {
  const campaign = useCurrentCampaign();
  const complete = campaign.missing.length === 0;
  const brandIsGone = campaign.brand !== null && campaign.brand.name === null;
  const plan = usePlan(campaign.id, campaign.revision, complete && !brandIsGone);
  const navigate = useNavigate();
  const store = useStoreCampaign();
  const skip = useMutation({
    mutationFn: (skip_steps: string[]) =>
      api.update(campaign.id, { revision: campaign.revision, skip_steps }),
    onSuccess: store,
  });
  const generate = useMutation({
    mutationFn: (revision: number) => api.generate(campaign.id, revision),
    onSuccess: async (started) => {
      store(started);
      await navigate(`/campaigns/${campaign.id}/content`);
    },
  });

  if (!complete) {
    return (
      <div className="empty">
        <h2>The brief is not complete</h2>
        <p>
          Still missing: {list(campaign.missing.map(words))}. Which steps the plan needs depends on
          them.
        </p>
        <Link className="button primary" to={`/campaigns/${campaign.id}/brief`}>
          Complete the brief
        </Link>
      </div>
    );
  }
  if (brandIsGone) {
    return (
      <div className="empty">
        <h2>The brand of this campaign was deleted</h2>
        <p>Choose another one, or none. Then the plan is made again.</p>
        <Link className="button primary" to={`/campaigns/${campaign.id}/brief`}>
          Open the brief
        </Link>
      </div>
    );
  }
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

  const { steps, deliverables, expected_calls, max_calls } = plan.data;
  const blocked = blocksNewRun(campaign.run);
  const current = plan.data.revision === campaign.revision && !plan.isPlaceholderData;
  const toggle = (id: string, include: boolean) =>
    skip.mutate(
      include
        ? campaign.skip_steps.filter((step) => step !== id)
        : [...campaign.skip_steps, id],
    );
  return (
    <>
      <p className="lead">
        You get: {list(deliverables.map((d) => d.title.toLowerCase()))}. The steps run in this
        order, and some at the same time.
      </p>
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
          {steps.map((step) => (
            <tr key={step.id} className={step.status === "runs" ? undefined : "off"}>
              <th scope="row">{step.name}</th>
              <td>{step.description}</td>
              <td>
                {step.status === "not_needed" ? (
                  "Not needed for this campaign"
                ) : step.optional ? (
                  <label className="choice">
                    <input
                      type="checkbox"
                      checked={step.status === "runs"}
                      disabled={skip.isPending || !current}
                      onChange={(event) => toggle(step.id, event.target.checked)}
                    />
                    Include<span className="hidden"> {step.name}</span>
                  </label>
                ) : (
                  "Always"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {skip.error && <Problem title="The step was not changed" error={skip.error} />}

      <section className="signoff" aria-labelledby="approve">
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
            {expected_calls} if no text needs a second try. The run pauses at {max_calls}.
          </dd>
          <dt>Answered by</dt>
          <dd>
            {plan.data.simulated
              ? "The offline demo. No model is called and nothing leaves this server."
              : plan.data.provider}
          </dd>
          {plan.data.data_use_notice && (
            <>
              <dt>Your data</dt>
              <dd>{plan.data.data_use_notice}</dd>
            </>
          )}
          {campaign.content.length > 0 && (
            <>
              <dt>Existing texts</dt>
              <dd>Each text gets a new version. The versions you have, edits too, are kept.</dd>
            </>
          )}
        </dl>
        {generate.error && <Problem title="The run did not start" error={generate.error} />}
        {blocked && campaign.run ? (
          <Notice title={`The last run is ${runLabel(campaign.run.status).toLowerCase()}`}>
            It has to finish, or you <Link to={`/campaigns/${campaign.id}/content`}>cancel it</Link>, before
            another one can start.
          </Notice>
        ) : (
          <button
            type="button"
            className="primary"
            disabled={generate.isPending || skip.isPending || !current}
            onClick={() => generate.mutate(plan.data.revision)}
          >
            {generate.isPending
              ? "Starting..."
              : `Approve and generate (${count(expected_calls, "call")})`}
          </button>
        )}
      </section>
    </>
  );
}
