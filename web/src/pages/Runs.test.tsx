import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { RunDetail, RunListItem, RunStep, StepDetail } from "../api/runs";
import { SESSION, TEXTS } from "../test-content";
import { type Answers, openPage, refusal } from "./open-page";

const NOW = "2026-07-01T10:00:00Z";
const ITEM: RunListItem = {
  id: "run-1",
  workflow: "Full campaign",
  status: "completed",
  reason: null,
  campaign: { id: "cmp-1", name: "Summer" },
  steps_total: 3,
  steps_done: 2,
  steps_failed: 1,
  steps_skipped: 0,
  llm_calls: 12,
  total_tokens: 34_567,
  usage_complete: true,
  created_at: NOW,
  updated_at: NOW,
};
const STEP: RunStep = {
  id: "positioning",
  name: "Brand strategist",
  status: "waiting_for_approval",
  optional: false,
  attempts: 1,
  seconds: 3.2,
  models: ["groq/some-model"],
  calls: 1,
  input_tokens: 900,
  output_tokens: 300,
  usage_complete: true,
  retries: 2,
  fallback_from: null,
  detail: null,
  error: null,
  error_type: null,
  notes: [],
  review_score: null,
  revisions: 0,
  taken_from: null,
  edited: false,
  result: { title: "Positioning", kind: "strategy.positioning@1", text: null },
};
const RUN: RunDetail = {
  id: "run-1",
  workflow: "Full campaign",
  status: "waiting_for_approval",
  running: false,
  elsewhere: false,
  pausing: false,
  reason: null,
  error: null,
  resume_after: null,
  can_resume: false,
  can_pause: false,
  can_cancel: true,
  can_decide: true,
  can_delete: false,
  simulated: false,
  campaign: null,
  created_at: NOW,
  updated_at: NOW,
  llm_calls: 1,
  input_tokens: 900,
  output_tokens: 300,
  usage_complete: true,
  limits: { max_llm_calls: 60, max_total_tokens: 400_000, max_wall_seconds: 1800 },
  events_cut: false,
  steps: [STEP],
};
const DETAIL: StepDetail = {
  run_id: "run-1",
  run_status: "waiting_for_approval",
  workflow: "Full campaign",
  campaign: null,
  simulated: false,
  can_decide: true,
  step: STEP,
  data: {
    positioning_statement: "The bottle for the way to work",
    value_propositions: ["Cold for a day", "No leaks"],
    messaging_pillars: [{ name: "Cold", message: "Stays cold", proof_points_needed: [] }],
    opportunities: [{ statement: "A niche", basis: "model_assumption", evidence_ids: [] }],
  },
  html: "<p>The bottle for the way to work</p>",
  language: null,
  review_html: null,
  limits: null,
  calls: [],
  claims: [
    {
      statement: "Most bottles leak",
      basis: "external_source",
      verdict: "unsupported",
      note: "The source does not say it.",
      source_ids: ["ev-1"],
    },
  ],
  sources: [
    {
      id: "ev-1",
      title: "A test of bottles",
      source: "https://example.org/test",
      url: "https://example.org/test",
      excerpt: "We tested bottles.",
      retrieved_at: NOW,
    },
  ],
};
const page = (runs: RunListItem[], more: object = {}) => ({
  runs,
  total: runs.length,
  unreadable: [],
  next: null,
  ...more,
});

it("lists every run with its campaign, filters them and shows more", async () => {
  const other = { ...ITEM, id: "run-2", workflow: "Ads", campaign: null, steps_skipped: 1 };
  const { user, router } = openPage("/runs", {
    "GET /runs": [200, page([ITEM], { total: 2, next: "c+1", unreadable: ["run-9"] })],
    "GET /runs?cursor=c%2B1": [200, page([other], { total: 2 })],
    "GET /runs?status=failed": [200, page([])],
  });
  const first = (await screen.findByRole("link", { name: "Full campaign" })).closest("tr");
  expect(first?.textContent).toContain("2 of 31 failed");
  expect(within(first as HTMLElement).getByRole("link", { name: "Summer" })).toBeTruthy();
  expect(screen.getByText(/1 stored run cannot be read/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Show more" }));
  await screen.findByRole("link", { name: "Ads" });

  await user.selectOptions(screen.getByLabelText("Status"), "Failed");
  await screen.findByText(/No run has this status/);
  expect(router.state.location.search).toBe("?status=failed");
});

it("shows long errors, waiting times and what a run can do", async () => {
  const error = `Status 500\n${"trace ".repeat(200)}`;
  const failed: RunDetail = {
    ...RUN,
    status: "paused",
    reason: "The daily limit is reached.",
    resume_after: 90.4,
    can_resume: true,
    can_decide: false,
    events_cut: true,
    steps: [{ ...STEP, status: "failed", error, attempts: 2, result: null }],
  };
  const { user, sent } = openPage("/runs/run-1", {
    "GET /runs/run-1": [200, failed],
    "POST /runs/run-1/resume": [202, { ...failed, status: "running", running: true }],
  });
  await screen.findByText(/The daily limit is reached/);
  expect(screen.getByText(/asks to wait 1 min 31 s/)).toBeTruthy();
  expect(screen.getByText("attempt 2")).toBeTruthy();
  expect(screen.getByText(/of the first steps are too low/)).toBeTruthy();
  const summary = screen.getByText("Status 500");
  expect(summary.closest("details")?.open).toBe(false);
  await user.click(screen.getByRole("button", { name: "Resume" }));
  await screen.findByText(/^Running/);
  expect(sent).toEqual([["POST /runs/run-1/resume", null]]);
});

it("resumes an interrupted run of no campaign at once: nothing works on it any more", async () => {
  const stopped: RunDetail = { ...RUN, status: "interrupted", can_resume: true, steps: [] };
  const { user, sent } = openPage("/runs/run-1", {
    "GET /runs/run-1": [200, stopped],
    "POST /runs/run-1/resume": [202, { ...stopped, status: "running", running: true }],
  });
  await screen.findByText(/^The program that executed this run has stopped\./);
  expect(screen.getByText("Interrupted")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Resume" }));
  await screen.findByText(/^Running/);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(sent).toEqual([["POST /runs/run-1/resume", null]]);
});

/** A suggested type: it is over, and no campaign will ever take its record along. */
const ADVICE: RunDetail = {
  ...RUN,
  workflow: "Suggest a campaign type",
  status: "completed",
  can_cancel: false,
  can_decide: false,
  can_delete: true,
  steps: [],
};

it("deletes the record of a run that no campaign has, after a question", async () => {
  const { user, sent, router, answers } = openPage("/runs/run-1", {
    "GET /runs/run-1": [200, ADVICE],
    "DELETE /runs/run-1": [204, null],
  });
  await user.click(await screen.findByRole("button", { name: "Delete the record..." }));
  let dialog = within(screen.getByRole("dialog", { name: "Delete the record of this run?" }));
  expect(dialog.getByText(/This cannot be undone\./)).toBeTruthy();
  await user.click(dialog.getByRole("button", { name: "Keep it" }));
  expect(sent).toEqual([]);

  answers["GET /runs"] = [200, page([])];
  await user.click(screen.getByRole("button", { name: "Delete the record..." }));
  dialog = within(screen.getByRole("dialog", { name: "Delete the record of this run?" }));
  await user.click(dialog.getByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/runs"));
  expect(sent).toEqual([["DELETE /runs/run-1", null]]);
});

it("keeps the page of a run whose record the server does not delete", async () => {
  const refused = refusal("conflict", "Run run-1 is executing; wait or cancel it.");
  const { user, router } = openPage("/runs/run-1", {
    "GET /runs/run-1": [200, { ...ADVICE, status: "interrupted", can_resume: true }],
    "DELETE /runs/run-1": [409, refused],
  });
  await user.click(await screen.findByRole("button", { name: "Delete the record..." }));
  const dialog = within(screen.getByRole("dialog", { name: "Delete the record of this run?" }));
  expect(dialog.getByText(/cannot be resumed after that/)).toBeTruthy();
  await user.click(dialog.getByRole("button", { name: "Delete for good" }));
  await screen.findByText("The record was not deleted");
  expect(screen.getByText(/is executing; wait or cancel it/)).toBeTruthy();
  expect(router.state.location.pathname).toBe("/runs/run-1");
});

it("offers the delete only to an owner, and never for the run of a campaign", async () => {
  const mine = { ...ADVICE, campaign: { id: "cmp-1", name: "Summer" }, can_delete: false };
  const first = openPage("/runs/run-1", { "GET /runs/run-1": [200, mine] });
  await screen.findByText(/^Completed/);
  expect(screen.queryByRole("button", { name: "Delete the record..." })).toBeNull();
  first.unmount();

  const approver = { ...SESSION, permissions: ["read", "edit", "approve", "send"] };
  openPage("/runs/run-1", {
    "GET /session": [200, approver],
    "GET /runs/run-1": [200, { ...ADVICE, status: "paused", can_resume: true }],
  });
  await screen.findByRole("button", { name: "Resume" });
  expect(screen.queryByRole("button", { name: "Delete the record..." })).toBeNull();
});

it("says which steps an earlier run did, and links to it", async () => {
  const taken = {
    ...STEP,
    status: "succeeded",
    detail: "taken over from run-0, as edited",
    attempts: 0,
    calls: 0,
    seconds: null,
    models: [],
    taken_from: { id: "run-0", started_at: NOW },
    edited: true,
  };
  const own = { ...STEP, id: "copy", name: "Copywriter", status: "succeeded" };
  openPage("/runs/run-1", {
    "GET /runs/run-1": [200, { ...RUN, status: "completed", steps: [taken, own] }],
    "GET /runs/run-1/steps/positioning": [200, { ...DETAIL, can_decide: false, step: taken }],
  });
  await screen.findByText("Completed: 1 step done, 1 taken over");
  const row = screen.getByRole("row", { name: /^Brand strategist/ });
  expect(within(row).getByText("taken over")).toBeTruthy();
  expect(row.textContent).toContain("with your edits, from the run of");
  expect(row.textContent).not.toContain("run-0");
  const earlier = within(row).getByRole("link", { name: /^run of/ });
  expect(earlier.getAttribute("href")).toBe("/runs/run-0");

  openPage("/runs/run-1/steps/positioning", {
    "GET /runs/run-1/steps/positioning": [
      200,
      { ...DETAIL, can_decide: false, step: { ...taken, taken_from: { id: "run-0", started_at: null } } },
    ],
  });
  await screen.findByText(/^This run did not write it/);
  expect(screen.getByRole("link", { name: "run run-0" })).toBeTruthy();
});

it("leaves a run to the program that executes it", async () => {
  const other = { ...RUN, status: "running", running: true, elsewhere: true, can_cancel: false };
  openPage("/runs/run-1", { "GET /runs/run-1": [200, other] });
  await screen.findByText(/^Another program executes this run: a second server or the command line/);
  expect(screen.queryByRole("button", { name: /Pause|Cancel|Resume|Delete/ })).toBeNull();
});

const STEP_URL = "/runs/run-1/steps/positioning";
const WAITING: Answers = {
  [`GET ${STEP_URL}`]: [200, DETAIL],
  "GET /runs/run-1": [200, { ...RUN, status: "completed", can_cancel: false, steps: [] }],
};

it("shows a claim with its basis, the verdict and the source", async () => {
  openPage(STEP_URL, WAITING);
  // A claim in doubt opens the list by itself.
  const summary = await screen.findByText(/^1 claim: 1 from a source/);
  expect(summary.textContent).toContain("1 to check");
  expect(summary.closest("details")?.open).toBe(true);
  const claim = screen.getByText("Most bottles leak").closest("li") as HTMLElement;
  expect(claim.textContent).toContain("From a source");
  expect(claim.textContent).toContain("Not supported");
  const target = within(claim).getByRole("link", { name: "Source 1" }).getAttribute("href");
  const source = document.getElementById(target?.slice(1) ?? "") as HTMLElement;
  expect(within(source).getByRole("link", { name: "A test of bottles" }).getAttribute("href")).toBe(
    "https://example.org/test",
  );
});

it("keeps an edit that the server refuses, at its field, and approves the next one", async () => {
  const approve = `POST ${STEP_URL}/approve`;
  const { user, sent, answers, router } = openPage(STEP_URL, {
    ...WAITING,
    [approve]: [
      422,
      refusal("invalid_edit", "The result does not fit.", ["value_propositions.1: Too short"]),
    ],
  });
  await user.click(await screen.findByRole("button", { name: "Edit" }));
  // What an agent cites is not a field, and a group of one field is that field.
  expect(screen.queryByLabelText("Basis")).toBeNull();
  expect(screen.getByLabelText<HTMLInputElement>("Opportunity 1").value).toBe("A niche");
  const lines = screen.getByLabelText<HTMLTextAreaElement>("Value propositions");
  await user.clear(lines);
  await user.type(lines, "Cold for a day{Enter}No{Enter}");
  await user.type(screen.getByLabelText("Comment (optional)"), " Clearer ");
  await user.click(screen.getByRole("button", { name: "Approve with your changes" }));

  await screen.findByText("Line 2: Too short");
  expect(lines.value).toBe("Cold for a day\nNo\n");
  expect(document.activeElement).toBe(lines);
  const data = { ...DETAIL.data, value_propositions: ["Cold for a day", "No"] };
  expect(sent).toEqual([[approve, { comment: "Clearer", data }]]);

  answers[approve] = [202, { ...RUN, status: "running", running: true }];
  await user.type(lines, "Easy to clean");
  expect(screen.queryByText("Line 2: Too short")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Approve with your changes" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/runs/run-1"));
});

it("has the form of a campaign text for a result of that kind", async () => {
  const kind = "content.core_copy@1";
  const text = TEXTS[kind];
  const approve = `POST ${STEP_URL}/approve`;
  const { user, sent, router } = openPage(STEP_URL, {
    ...WAITING,
    [`GET ${STEP_URL}`]: [
      200,
      {
        ...DETAIL,
        ...text,
        language: "it",
        step: { ...STEP, result: { title: "Core copy", kind, text: null } },
      },
    ],
    [approve]: [202, { ...RUN, status: "running", running: true }],
  });
  await screen.findByRole("button", { name: "Edit" });
  // So that a screen reader reads it with the right voice, before and while it is edited.
  expect(document.querySelector(".reading")?.getAttribute("lang")).toBe("it");
  await user.click(screen.getByRole("button", { name: "Edit" }));
  const tagline = screen.getByLabelText<HTMLInputElement>("Tagline");
  expect(tagline.lang).toBe("it");
  await user.clear(tagline);
  await user.click(screen.getByRole("button", { name: "Approve with your changes" }));
  // The limits are known here, so nothing is sent that the server would refuse.
  expect(sent).toEqual([]);
  expect(document.activeElement).toBe(tagline);
  expect(tagline.getAttribute("aria-invalid")).toBe("true");
  await user.type(tagline, "New");
  await user.click(screen.getByRole("button", { name: "Add a headline" }));
  await user.keyboard("One more");
  await user.click(screen.getByRole("button", { name: "Approve with your changes" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/runs/run-1"));
  const headlines = [...(text?.data.headlines as string[]), "One more"];
  expect(sent).toEqual([
    [approve, { comment: "", data: { ...text?.data, tagline: "New", headlines } }],
  ]);
});

it("sends no data when nothing was changed, and says when the run waits no longer", async () => {
  const approve = `POST ${STEP_URL}/approve`;
  const { user, sent } = openPage(STEP_URL, {
    ...WAITING,
    [approve]: [409, refusal("conflict", "The step does not wait.")],
  });
  await user.click(await screen.findByRole("button", { name: "Edit" }));
  await user.click(screen.getByRole("button", { name: "Approve" }));
  await screen.findByText("The run no longer waits for this");
  expect(sent).toEqual([[approve, { comment: "" }]]);
});

it("keeps the changes when somebody else has decided", async () => {
  const { user, answers } = openPage(STEP_URL, {
    ...WAITING,
    [`POST ${STEP_URL}/approve`]: [409, refusal("conflict", "The step does not wait.")],
  });
  await user.click(await screen.findByRole("button", { name: "Edit" }));
  const statement = screen.getByLabelText<HTMLInputElement>("Positioning statement");
  await user.type(statement, "!");
  await user.click(screen.getByRole("button", { name: "Approve with your changes" }));
  answers[`GET ${STEP_URL}`] = [200, { ...DETAIL, can_decide: false }];
  await user.click(await screen.findByRole("button", { name: "Load it again" }));
  await screen.findByText("This result does not wait any more");
  expect(statement.value).toBe("The bottle for the way to work!");
  const approve = screen.getByRole<HTMLButtonElement>("button", { name: /^Approve/ });
  expect(approve.disabled).toBe(true);
});

it("offers no decision while other steps run, and none for a finished step", async () => {
  openPage(STEP_URL, {
    ...WAITING,
    [`GET ${STEP_URL}`]: [200, { ...DETAIL, can_decide: false, run_status: "running" }],
  });
  await screen.findByText(/when the steps that run beside it have finished/);
  expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
});

it("says when there is no such run or result", async () => {
  openPage("/runs/run-7", {});
  await screen.findByRole("heading", { name: "Run not found" });
  openPage("/runs/run-1/steps/nothing", {});
  await screen.findByRole("heading", { name: "No result here" });
});
