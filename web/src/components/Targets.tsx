import { Trash2 } from "lucide-react";
import { type SubmitEvent, useId, useState } from "react";
import type { Campaign } from "../api/client";
import { type Metric, type Target, resultsApi, useChangeResults } from "../api/results";
import { useMay } from "../lib/may";
import { CHANNEL_METRICS, METRICS, METRIC_NAMES, metricText } from "../lib/metrics";
import { count, list } from "../lib/text";
import { Value } from "./MetricsTable";
import { Problem, State } from "./ui";

/** Targets that are met by staying under them. The server knows them too. */
const CEILINGS: Metric[] = ["spend", "cpc", "cpa"];

/** A service counted something, and says that there can be more. */
const canBeMore = ({ known, missing }: Target) => known !== null && missing.length === 0;

function stateOf(target: Target) {
  if (target.state === "no_data") {
    return <State mark="open">{canBeMore(target) ? "Undecided" : "No data"}</State>;
  }
  if (target.state === "met") {
    return <State mark="done">{target.at_most ? "Within" : "Reached"}</State>;
  }
  return target.at_most ? (
    <State mark="failed">Over</State>
  ) : (
    <State mark="warning">Not reached</State>
  );
}

/** What was measured. What only some channels report is a lower limit too, but without the
 * others it says little, so it is shown only if it decides. */
function measuredText(target: Target): string | null {
  const { metric, measured, known, state } = target;
  if (measured !== null) return metricText(metric, measured);
  const shown = state !== "no_data" || canBeMore(target);
  return shown && known !== null ? `At least ${metricText(metric, known)}` : null;
}

export function Targets({
  campaign,
  targets,
  website,
}: {
  campaign: Campaign;
  targets: Target[];
  /** Whether there are visits, or a service that can tell them. */
  website: boolean;
}) {
  const remove = useChangeResults(campaign.id, (metric: Metric) =>
    resultsApi.deleteTarget(campaign.id, metric),
  );
  const mayEdit = useMay("edit");
  return (
    <>
      {targets.length > 0 && (
        <table className="targets">
          <caption className="hidden">Targets of this campaign</caption>
          <thead>
            <tr>
              <th scope="col">Target</th>
              <th scope="col">Measured</th>
              <th scope="col">State</th>
              <th scope="col">
                <span className="hidden">Remove</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {targets.map((target) => (
              <tr key={target.metric}>
                <th scope="row">
                  {METRICS[target.metric].label}{" "}
                  <span className="sub">
                    {target.at_most ? "at most" : "at least"}{" "}
                    {metricText(target.metric, target.target)}
                  </span>
                </th>
                <td>
                  <Value>{measuredText(target)}</Value>
                  {canBeMore(target) && <span className="sub">Some can be missing</span>}
                  {target.missing.length > 0 && (
                    <span className="sub">
                      {METRICS[target.metric].label}{" "}
                      {METRICS[target.metric].unit === "money" ? "is" : "are"} missing for{" "}
                      {target.missing.length > 5
                        ? count(target.missing.length, "channel")
                        : list(target.missing)}
                    </span>
                  )}
                </td>
                <td>{stateOf(target)}</td>
                <td>
                  {mayEdit && (
                    <button
                      type="button"
                      className="icon quiet"
                      title={`Remove ${METRICS[target.metric].label}`}
                      disabled={remove.isPending}
                      onClick={() => remove.mutate(target.metric)}
                    >
                      <Trash2 />
                      <span className="hidden">Remove {METRICS[target.metric].label}</span>
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {remove.error && <Problem title="The target was not removed" error={remove.error} />}
      {mayEdit ? (
        <TargetForm campaign={campaign} metrics={website ? METRIC_NAMES : CHANNEL_METRICS} />
      ) : (
        targets.length === 0 && <p>There are none. An editor can set them.</p>
      )}
    </>
  );
}

function TargetForm({ campaign, metrics }: { campaign: Campaign; metrics: Metric[] }) {
  const id = useId();
  const [metric, setMetric] = useState<Metric>("clicks");
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState("");
  const set = useChangeResults(campaign.id, (target: { metric: Metric; value: number }) =>
    resultsApi.setTarget(campaign.id, target.metric, target.value),
  );
  const percent = METRICS[metric].unit === "share";
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const number = Number(value);
    if (!(number > 0) || (percent && number > 100)) {
      setProblem(percent ? "A number above 0, up to 100" : "A number above 0");
      return;
    }
    setProblem("");
    set.mutate({ metric, value: percent ? number / 100 : number }, { onSuccess: () => setValue("") });
  };
  return (
    <form className="line-form" onSubmit={submit} noValidate>
      <div className="field">
        <label htmlFor={`${id}-metric`}>Number</label>
        <select
          id={`${id}-metric`}
          value={metric}
          onChange={(event) => setMetric(event.target.value as Metric)}
        >
          {metrics.map((name) => (
            <option key={name} value={name}>
              {METRICS[name].label}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={`${id}-value`}>
          {CEILINGS.includes(metric) ? "At most" : "At least"}
          {percent && " (%)"}
        </label>
        <input
          id={`${id}-value`}
          type="number"
          min={0}
          step="any"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? `${id}-problem` : undefined}
        />
      </div>
      <button type="submit" disabled={set.isPending}>
        Set the target
      </button>
      {problem && (
        <p className="error" id={`${id}-problem`}>
          {problem}
        </p>
      )}
      {set.error && <Problem title="The target was not set" error={set.error} />}
    </form>
  );
}
