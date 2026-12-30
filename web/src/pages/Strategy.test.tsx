import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Campaign, Run } from "../api/client";
import type { Strategy } from "../api/strategy";
import { NO_OPTIONS } from "../test-content";
import { openPage } from "./open-page";

const NOW = "2026-07-01T10:00:00Z";
const RUN: Run = {
  id: "run-2",
  status: "completed",
  running: false,
  reason: null,
  error: null,
  resume_after: null,
  change: null,
  can_resume: false,
  can_cancel: false,
  simulated: false,
  steps: [],
  texts: [],
  llm_calls: 3,
  total_tokens: 900,
  usage_complete: true,
  started_at: NOW,
};
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "full-campaign",
  status: "planned",
  revision: 2,
  dates: { start: null, end: null },
  duration_problem: null,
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
  run: RUN,
  content: [],
  created_at: NOW,
  updated_at: NOW,
  archived_at: null,
};
const PART = {
  step_id: "audience",
  kind: "research.audience@1",
  title: "Audience research",
  edited: false,
  made_by: { id: "run-2", started_at: NOW },
  taken_over: false,
  html: "<p>People on trains</p>",
  claims: [],
  sources: [],
};
const PLAN = {
  id: "itm-1",
  version: 3,
  outdated: false,
  outdated_by: [],
  updated_at: NOW,
  html: "<p>Weeks</p>",
};
const FOUND: Strategy = {
  run: {
    id: "run-2",
    started_at: NOW,
    simulated: false,
    outdated: false,
    outdated_by: [],
    newest: true,
  },
  parts: [PART],
  lost: 0,
  has_run: true,
  plan: PLAN,
};
const NOTHING: Strategy = { run: null, parts: [], lost: 0, has_run: false, plan: null };

function open(strategy: Partial<Strategy>, run: Run | null = RUN) {
  return openPage("/campaigns/cmp-1/strategy", {
    "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, run }],
    "GET /campaigns/cmp-1/strategy": [200, { ...FOUND, ...strategy }],
  });
}

it("shows the findings, the run they are from and the plan", async () => {
  open({});
  await screen.findByText("People on trains");
  expect(screen.getByRole("link", { name: /^run of/ }).getAttribute("href")).toBe("/runs/run-2");
  expect(screen.getByRole("link", { name: "Version 3 of this text" }).getAttribute("href")).toBe(
    "/campaigns/cmp-1/content/itm-1",
  );
  expect(screen.queryByText(/older brief/)).toBeNull();
});

it("names the earlier run that found something out", async () => {
  const earlier = { id: "run-1", started_at: "2026-06-30T10:00:00Z" };
  const taken = { ...PART, made_by: earlier, taken_over: true };
  const links = (note: HTMLElement) =>
    within(note)
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
  // It is said once if it holds for everything, and else where it holds.
  const { unmount } = open({ parts: [taken, { ...taken, step_id: "market", title: "Market" }] });
  const all = await screen.findByText(/^Found out in the/);
  expect(all.textContent).toMatch(/^Found out in the run of .*\. The run of .* took it over\./);
  expect(links(all)).toEqual(["/runs/run-1", "/runs/run-2"]);
  unmount();

  open({ parts: [taken, { ...PART, step_id: "market", title: "Market" }] });
  const one = await screen.findByText(/^Found out in the/);
  expect(one.textContent).toMatch(/ and taken over from there\.$/);
  expect(links(one)).toEqual(["/runs/run-1"]);
  expect(one.closest("section")?.textContent).toContain("Audience research");
});

it("says when the findings answer an older brief", async () => {
  open({ run: { ...FOUND.run, outdated: true, outdated_by: ["brief"] } as Strategy["run"] });
  await screen.findByText("These findings answer an older brief");
  expect(screen.getByText(/^The brief changed after this run, /)).toBeTruthy();
});

it("says when the findings are from before the sources changed", async () => {
  open({ run: { ...FOUND.run, outdated: true, outdated_by: ["sources"] } as Strategy["run"] });
  await screen.findByText("These findings answer older sources");
});

it("says when the record of a later run is gone", async () => {
  open({ run: { ...FOUND.run, newest: false } as Strategy["run"], lost: 1 });
  await screen.findByText(/this is what an earlier run found out/);
});

it("says when all records are gone but the plan is not", async () => {
  open({ run: null, parts: [], lost: 2 });
  await screen.findByText(/2 records of this campaign cannot be read or were deleted/);
  expect(screen.getByText("Weeks")).toBeTruthy();
});

it("leads to the plan before the first run, and waits for a running one", async () => {
  open(NOTHING, null);
  await screen.findByRole("heading", { name: "No strategy yet" });
  open({ ...NOTHING, has_run: true }, { ...RUN, status: "running", running: true });
  await screen.findByRole("heading", { name: "Nothing found out yet" });
});
