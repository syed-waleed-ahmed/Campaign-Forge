import { expect, it } from "vitest";
import type { RunStep } from "../api/runs";
import { claimCount, runState, stepMark, took, usage, verdictLabel } from "./runs";

const STEP: RunStep = {
  id: "plan",
  name: "Marketing plan",
  status: "succeeded",
  optional: false,
  attempts: 1,
  seconds: 2,
  models: ["groq/some-model"],
  calls: 1,
  input_tokens: 900,
  output_tokens: 300,
  usage_complete: true,
  retries: 0,
  fallback_from: null,
  detail: null,
  error: null,
  error_type: null,
  notes: [],
  review_score: null,
  revisions: 0,
  result: null,
};

it("says how long something took", () => {
  expect([0.04, 4.21, 9.99, 59.4, 60, 185, 3600, 7199, 7800].map(took)).toEqual([
    "0.0 s",
    "4.2 s",
    "10 s",
    "59 s",
    "1 min",
    "3 min 5 s",
    "1 h",
    "1 h 59 min",
    "2 h 10 min",
  ]);
});

it("sums up the calls of a step", () => {
  expect(usage(STEP)).toBe("1 call, 1,200 tokens, groq/some-model");
  expect(usage({ ...STEP, calls: 2, retries: 1, usage_complete: false })).toBe(
    "2 calls, 1,200 tokens or more, 1 retry, groq/some-model",
  );
  expect(usage({ ...STEP, calls: 0 })).toBe("");
});

it("does not call a run interrupted that another program may execute", () => {
  const campaign = { id: "cmp-1", name: "Summer" };
  expect(runState({ status: "interrupted", campaign })).toBe("Interrupted");
  expect(runState({ status: "interrupted", campaign: null })).toBe("Interrupted, or runs elsewhere");
  expect(runState({ status: "running", campaign: null })).toBe("Running");
  expect(stepMark("interrupted")).toEqual({ label: "interrupted", mark: "waiting" });
});

it("counts claims by what they rest on", () => {
  const claim = { statement: "x", verdict: null, note: "", source_ids: [] };
  const claims = (["model_assumption", "external_source", "model_assumption"] as const).map(
    (basis) => ({ ...claim, basis }),
  );
  expect(claimCount(claims)).toBe("3 claims: 1 from a source, 2 assumptions");
});

it("marks only a verdict that asks for a look", () => {
  expect(verdictLabel("supported").doubt).toBe(false);
  expect(verdictLabel("partially_supported")).toEqual({ label: "Partly supported", doubt: true });
  expect(verdictLabel("of a later version")).toEqual({ label: "of a later version", doubt: false });
});
