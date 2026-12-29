import type { RunStatus } from "../api/client";
import type { Claim, RunDetail, RunListItem, RunStep } from "../api/runs";
import { type Mark, count, runLabel, stepState } from "./text";

/** The states a run can stay in, in the order of the filter. */
export const FILTERS = [
  "running",
  "waiting_for_approval",
  "paused",
  "interrupted",
  "failed",
  "completed",
  "cancelled",
] as const satisfies RunStatus[];

/** A run by itself does not always generate a campaign. */
export function runName(status: RunStatus): string {
  return status === "running" ? "Running" : runLabel(status);
}

/**
 * The state of one run. The servers know of each other. A run that no campaign started can also
 * be going on in the command line or in the Streamlit app, which do not say so.
 */
export function runState({ status, campaign }: Pick<RunListItem, "status" | "campaign">): string {
  return status === "interrupted" && !campaign ? "Interrupted, or runs elsewhere" : runName(status);
}

export function stepMark({ status, taken_from }: Pick<RunStep, "status" | "taken_from">): {
  label: string;
  mark: Mark;
} {
  if (taken_from) return stepState("taken_over");
  if (status === "interrupted") return { label: "interrupted", mark: "waiting" };
  // Here it can also be the result of a failed step that was missing.
  if (status === "skipped") return { label: "skipped", mark: "skipped" };
  return stepState(status);
}

/** "3 of 5 steps", what became of the others, and how many an earlier run had done. */
export function progress({ steps }: Pick<RunDetail, "steps">): string {
  const own = steps.filter((step) => !step.taken_from);
  const taken = steps.length - own.length;
  const number = (status: string) => own.filter((step) => step.status === status).length;
  return [
    ...(own.length > 0 ? [`${number("succeeded")} of ${count(own.length, "step")}`] : []),
    ...rest(number("failed"), number("skipped")),
    ...(taken > 0 ? [`${taken} taken over`] : []),
  ].join(", ");
}

export function rest(failed: number, skipped: number): string[] {
  return [...(failed ? [`${failed} failed`] : []), ...(skipped ? [`${skipped} skipped`] : [])];
}

/** How long something took: "4.2 s", "3 min 5 s", "2 h 10 min". */
export function took(seconds: number): string {
  if (seconds < 9.95) return `${seconds.toFixed(1)} s`;
  const whole = Math.round(seconds);
  if (whole < 60) return `${whole} s`;
  if (whole < 3600) return joined(Math.floor(whole / 60), "min", whole % 60, "s");
  return joined(Math.floor(whole / 3600), "h", Math.floor((whole % 3600) / 60), "min");
}

function joined(big: number, one: string, small: number, other: string): string {
  return small ? `${big} ${one} ${small} ${other}` : `${big} ${one}`;
}

export function tokens(step: Pick<RunStep, "input_tokens" | "output_tokens">): number {
  return step.input_tokens + step.output_tokens;
}

/** What the model calls of a step used, in one line. Empty if it made none. */
export function usage(step: RunStep): string {
  if (step.calls === 0) return "";
  return [
    count(step.calls, "call"),
    count(tokens(step), "token") + (step.usage_complete ? "" : " or more"),
    ...(step.retries > 0 ? [count(step.retries, "retry", "retries")] : []),
    ...step.models,
  ].join(", ");
}

/** The label of a claim, and how to count several of them. The best founded come first. */
const BASIS: Record<Claim["basis"], [label: string, one: string, many: string]> = {
  external_source: ["From a source", "from a source", "from sources"],
  user_provided: ["From you", "from you", "from you"],
  stored_memory: ["From memory", "from memory", "from memory"],
  derived: ["Derived", "derived", "derived"],
  model_assumption: ["Assumption", "assumption", "assumptions"],
};

export function basisLabel(basis: Claim["basis"]): string {
  return BASIS[basis][0];
}

/** "3 claims: 1 from a source, 2 assumptions" */
export function claimCount(claims: Claim[]): string {
  const parts = Object.entries(BASIS).flatMap(([basis, [, one, many]]) => {
    const number = claims.filter((claim) => claim.basis === basis).length;
    return number > 0 ? [`${number} ${number === 1 ? one : many}`] : [];
  });
  return `${count(claims.length, "claim")}: ${parts.join(", ")}`;
}

const VERDICTS: Record<string, [label: string, doubt: boolean]> = {
  supported: ["Supported", false],
  partially_supported: ["Partly supported", true],
  unsupported: ["Not supported", true],
  not_checked: ["Not checked", false],
};

/** What the fact check of the run said about a claim. */
export function verdictLabel(verdict: string): { label: string; doubt: boolean } {
  const [label, doubt] = VERDICTS[verdict] ?? [verdict, false];
  return { label, doubt };
}
