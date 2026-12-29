import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Campaign, ContentSummary, Plan, PlanStep, Run } from "../api/client";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";
import { moment } from "../lib/text";
import { NO_OPTIONS } from "../test-content";

const NOW = "2026-07-01T10:00:00Z";
const FIRST_RUN = { id: "run-1", started_at: "2026-06-30T08:00:00Z" };
const step = (id: string, changes: Partial<PlanStep> = {}): PlanStep => ({
  id,
  name: id,
  description: `What ${id} does`,
  optional: false,
  status: "runs",
  taken_from: null,
  edited: false,
  ...changes,
});
const text = (name: string, title: string): ContentSummary => ({
  id: `itm-${name}`,
  name,
  title,
  kind: `content.${name}@1`,
  version: 1,
  origin: "generated",
  outdated: false,
  outdated_by: [],
  review: null,
  simulated: false,
  updated_at: NOW,
});
const RUN: Run = {
  id: "run-1",
  change: null,
  status: "completed",
  running: false,
  reason: null,
  error: null,
  resume_after: null,
  can_resume: false,
  can_cancel: false,
  simulated: false,
  started_at: FIRST_RUN.started_at,
  llm_calls: 14,
  total_tokens: 9000,
  usage_complete: true,
  texts: ["copy", "email"],
  steps: [],
};
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "full-campaign",
  status: "planned",
  revision: 2,
  brief: {
    product_name: "Bottle",
    product_description: "Steel",
    target_audience: "Commuters",
    goal: "Orders",
    tone: "Plain",
    channels: ["email"],
    ...NO_OPTIONS,
  },
  missing: [],
  skip_steps: [],
  brand: null,
  audience: null,
  dates: { start: null, end: null },
  duration_problem: null,
  run: RUN,
  content: [text("copy", "Core copy"), text("email", "Email sequence")],
  created_at: NOW,
  updated_at: NOW,
  archived_at: null,
};
const planned = (name: string, title: string, change: "written" | "kept" | "returns") => ({
  name,
  kind: `content.${name}@1`,
  title,
  change,
  edited: false,
});
const PLAN: Plan = {
  revision: 2,
  steps: [
    step("Research", { status: "taken_over", taken_from: FIRST_RUN }),
    step("Copy", { status: "taken_over", taken_from: FIRST_RUN, edited: true }),
    step("Email"),
    step("Check", { optional: true }),
  ],
  deliverables: [
    planned("copy", "Core copy", "kept"),
    { ...planned("email", "Email sequence", "written"), edited: true },
  ],
  expected_calls: 2,
  all_calls: 14,
  up_to_date: false,
  max_calls: 40,
  max_tokens: 100_000,
  channel_note: "",
  provider: "Groq",
  simulated: false,
  data_use_notice: null,
};

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
/** Every request, as "METHOD path body". */
let asked: string[];
const conflict = (message: string): Answer => [
  409,
  { error: { type: "conflict", message, details: [] } },
];

beforeEach(() => {
  asked = [];
  answers = {
    "GET /session": [
      200,
      { user: "api_key", expires_at: null, provider: "groq", simulated: false, version: "0" },
    ],
    "GET /campaigns/cmp-1": [200, CAMPAIGN],
    "GET /campaigns/cmp-1/plan": [200, PLAN],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const request = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      asked.push(typeof options.body === "string" ? `${request} ${options.body}` : request);
      const answer = answers[request];
      if (!answer) return Promise.reject(new TypeError("offline"));
      return Promise.resolve(new Response(JSON.stringify(answer[1]), { status: answer[0] }));
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function open(path: string) {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider
        router={createMemoryRouter(routes, { initialEntries: [`/campaigns/cmp-1/${path}`] })}
      />
    </QueryClientProvider>,
  );
}
const GENERATE = "POST /campaigns/cmp-1/generate";

it("says what is taken over, from when, and what is left to approve", async () => {
  open("plan");
  const row = await screen.findByRole("row", { name: /^Research/ });
  expect(within(row).getByText("Taken over")).toBeTruthy();
  expect(screen.getByText(new RegExp(`in the run of ${moment(FIRST_RUN.started_at)}`))).toBeTruthy();
  expect(within(screen.getByRole("row", { name: /^Copy/ })).getByText(/with your edits/)).toBeTruthy();
  expect(screen.getByText(/^2 of 14 if no text needs/)).toBeTruthy();
  expect(screen.getByText(/new version of the email sequence will not have your edits/)).toBeTruthy();
  expect(screen.getByText("Keeps").nextSibling?.textContent).toBe("Core copy");
  expect(screen.getByText("Writes").nextSibling?.textContent).toBe("Email sequence");
});

it("says which channels of the brief no text is for", async () => {
  const channel_note = "This plan has no ads, posts or emails for: instagram.";
  answers["GET /campaigns/cmp-1/plan"] = [200, { ...PLAN, channel_note }];
  open("plan");
  expect(await screen.findByText(channel_note)).toBeTruthy();
});

it("dates every step when they come from more than one run", async () => {
  const older = { id: "run-0", started_at: "2026-06-01T08:00:00Z" };
  const [first, ...rest] = PLAN.steps;
  const steps = [{ ...first, taken_from: older }, ...rest];
  answers["GET /campaigns/cmp-1/plan"] = [200, { ...PLAN, steps }];
  open("plan");
  const row = await screen.findByRole("row", { name: /^Research/ });
  expect(within(row).getByText(`from ${moment(older.started_at)}`)).toBeTruthy();
  expect(screen.queryByText(/^Steps marked as taken over/)).toBeNull();
});

it("sends the plan that is on the screen, and shows the new one when it changed", async () => {
  open("plan");
  const user = userEvent.setup();
  await screen.findByRole("button", { name: "Approve and generate (2 calls)" });
  answers[GENERATE] = conflict("The plan changed. Model calls now: 3, before: 2.");
  answers["GET /campaigns/cmp-1/plan"] = [200, { ...PLAN, expected_calls: 3 }];
  await user.click(screen.getByRole("button", { name: /^Approve/ }));
  expect(asked).toContain(
    `${GENERATE} ${JSON.stringify({ revision: 2, expected_calls: 2, fresh: false, only: null })}`,
  );
  await screen.findByRole("button", { name: "Approve and generate (3 calls)" });
  expect(screen.getByRole("alert").textContent).toContain("now: 3, before: 2");
});

it("has nothing to approve when every text fits, until another choice is made", async () => {
  answers["GET /campaigns/cmp-1/plan"] = [
    200,
    { ...PLAN, up_to_date: true, expected_calls: 0, deliverables: [] },
  ];
  answers["GET /campaigns/cmp-1/plan?fresh=true"] = [200, { ...PLAN, expected_calls: 14 }];
  answers["GET /campaigns/cmp-1/plan?only=email"] = [200, { ...PLAN, expected_calls: 1 }];
  open("plan");
  const user = userEvent.setup();
  await screen.findByText("Nothing to write");
  expect(screen.queryByRole("button", { name: /^Approve/ })).toBeNull();

  const choice = screen.getByLabelText("What to write");
  await user.selectOptions(choice, "Everything again");
  await screen.findByRole("button", { name: "Approve and generate (14 calls)" });
  expect(screen.getByText(/^14 if no text needs/)).toBeTruthy();
  await user.selectOptions(choice, "Email sequence again");
  await screen.findByRole("button", { name: "Approve and generate (1 call)" });
  await user.selectOptions(choice, "Only what is out of date");
  await screen.findByText("Nothing to write");
});

it("brings back texts of an earlier brief without a model call", async () => {
  answers["GET /campaigns/cmp-1/plan"] = [
    200,
    { ...PLAN, expected_calls: 0, deliverables: [planned("copy", "Core copy", "returns")] },
  ];
  open("plan");
  await screen.findByRole("button", { name: "Approve and bring back" });
  expect(screen.getByText("Brings back").nextSibling?.textContent).toBe(
    "Core copy. An earlier version is right again.",
  );
});

it("says so when only the report is behind", async () => {
  const deliverables = [planned("copy", "Core copy", "kept")];
  answers["GET /campaigns/cmp-1/plan"] = [200, { ...PLAN, expected_calls: 1, deliverables }];
  open("plan");
  await screen.findByText(/^Every text is up to date. This run only renews/);
  expect(screen.getByRole("button", { name: "Approve and generate (1 call)" })).toBeTruthy();
});

it("leads from a text to the plan that writes it again", async () => {
  answers["GET /campaigns/cmp-1/plan?only=email"] = [200, { ...PLAN, expected_calls: 1 }];
  open("content");
  const user = userEvent.setup();
  const again = { name: "Write again", description: "Email sequence" };
  await user.click(await screen.findByRole("link", again));
  await screen.findByRole("button", { name: "Approve and generate (1 call)" });
  expect(screen.getByLabelText<HTMLSelectElement>("What to write").value).toBe("only:email");
});

it("follows a run with small answers and reads the texts when one is finished", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const steps = [
    { id: "a", name: "Research", status: "succeeded", detail: null, error: null, taken_from: FIRST_RUN },
    { id: "b", name: "Copy", status: "running", detail: null, error: null, taken_from: null },
    { id: "c", name: "Email", status: "pending", detail: null, error: null, taken_from: null },
  ];
  const run: Run = { ...RUN, id: "run-2", status: "running", running: true, texts: [], steps };
  answers["GET /campaigns/cmp-1"] = [200, { ...CAMPAIGN, run, content: [] }];
  answers["GET /campaigns/cmp-1/run"] = [200, run];
  open("content");
  await screen.findByText(/^Generating: 0 of 2 steps/);
  expect(screen.getByText("taken over")).toBeTruthy();
  const campaigns = () => asked.filter((request) => request === "GET /campaigns/cmp-1").length;
  const before = campaigns();
  await vi.advanceTimersByTimeAsync(6000);
  expect(asked.filter((request) => request.endsWith("/run")).length).toBeGreaterThanOrEqual(3);
  expect(campaigns()).toBe(before);

  // The connection is lost, and the text is finished meanwhile.
  delete answers["GET /campaigns/cmp-1/run"];
  await vi.advanceTimersByTimeAsync(8000);
  await screen.findByText("This page may be out of date");
  const more: Run = { ...run, texts: ["copy"], steps: steps.map((s) => ({ ...s, status: "succeeded" })) };
  answers["GET /campaigns/cmp-1/run"] = [200, more];
  answers["GET /campaigns/cmp-1"] = [
    200,
    { ...CAMPAIGN, run: more, content: [text("copy", "Core copy")] },
  ];
  await vi.advanceTimersByTimeAsync(4000);
  await screen.findByRole("link", { name: "Core copy" });
  await waitFor(() => expect(screen.queryByText("This page may be out of date")).toBeNull());

  // It stops asking when the run is over.
  const over: Run = { ...more, status: "completed", running: false };
  answers["GET /campaigns/cmp-1/run"] = [200, over];
  answers["GET /campaigns/cmp-1"] = [200, { ...CAMPAIGN, run: over }];
  await vi.advanceTimersByTimeAsync(4000);
  await screen.findByText("Last run completed");
  const last = asked.length;
  await vi.advanceTimersByTimeAsync(10_000);
  expect(asked.length).toBe(last);
});
