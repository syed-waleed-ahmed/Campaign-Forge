import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Activity } from "../api/activity";
import type { Campaign } from "../api/client";
import { moment } from "../lib/text";
import { NO_OPTIONS } from "../test-content";
import { openPage, refusal } from "./open-page";

const NOW = "2026-07-01T10:00:00Z";
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "full-campaign",
  status: "active",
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
  run: null,
  content: [
    {
      id: "itm-1",
      name: "ads",
      kind: "content.ads@1",
      title: "Ads",
      version: 3,
      origin: "edited",
      outdated: false,
      outdated_by: [],
      review: "draft",
      simulated: false,
      critic_passed: null,
      updated_at: NOW,
    },
  ],
  created_at: NOW,
  updated_at: NOW,
  archived_at: null,
};

let id = 0;

function entry(kind: Activity["kind"], fields: Partial<Activity> = {}): Activity {
  return {
    id: ++id,
    at: NOW,
    kind,
    by: "person",
    person: null,
    item_id: null,
    version: null,
    run_id: null,
    status: null,
    note: "",
    copy_of: null,
    open_points: null,
    fields: [],
    fact: null,
    before: null,
    after: null,
    destination: null,
    part: null,
    ...fields,
  };
}

function open(entries: Activity[], next: number | null = null) {
  return openPage("/campaigns/cmp-1/history", {
    "GET /campaigns/cmp-1": [200, CAMPAIGN],
    "GET /campaigns/cmp-1/activity": [200, { entries, next }],
  });
}

/** What the page says for each entry, without its time. */
async function told(...entries: Activity[]): Promise<string[]> {
  const { unmount } = open(entries);
  const items = within(await screen.findByRole("list", { name: /^History/ })).getAllByRole("listitem");
  const texts = items.map((item) => item.textContent.replace(moment(NOW), ""));
  unmount();
  return texts;
}

it("says what happened in one line for each entry", async () => {
  expect(
    await told(
      entry("created"),
      entry("brief_changed", { fields: ["target_audience", "skip_steps", "dates"] }),
      entry("brief_changed", { fields: ["exclusions", "language"] }),
      entry("run_started", { run_id: "run-1" }),
      entry("run_stopped", { by: "program", run_id: "run-1", status: "failed" }),
      entry("text_edited", { item_id: "itm-1", version: 2 }),
      entry("text_corrected", { item_id: "itm-1", version: 3 }),
      entry("text_approved", { item_id: "itm-1", version: 3 }),
      entry("approval_withdrawn", { item_id: "itm-1", version: 3 }),
      entry("text_edited", { item_id: "gone", version: 1 }),
      entry("text_delivered", { by: "program", item_id: "itm-1", version: 3 }),
      entry("delivery_failed", { by: "program", item_id: "itm-1", version: 3, note: "HTTP 404." }),
    ),
  ).toEqual([
    "Campaign created",
    "Changed: audience, skipped steps and dates",
    "Changed: what must not be said and language of the texts",
    "Run started",
    "Run failed",
    "Edited: Ads, version 2",
    "Corrected from the fact sheet: Ads, version 3",
    "Approved: Ads, version 3",
    "Approval taken back: Ads, version 3",
    "Edited: a text, version 1",
    "Delivered to the webhook: Ads, version 3",
    "Not delivered to the webhook: Ads, version 3HTTP 404.",
  ]);
});

it("says which post or email went to which service", async () => {
  const there = { by: "program" as const, item_id: "itm-1", version: 3 };
  const post = { ...there, destination: "buffer", part: 2, status: "draft" };
  const email = { ...there, destination: "brevo", part: 1, status: "draft" };
  expect(
    await told(
      entry("text_delivered", post),
      entry("text_delivered", { ...post, status: "scheduled" }),
      entry("delivery_unknown", { ...post, note: "Look in Buffer first." }),
      entry("text_delivered", email),
      entry("delivery_failed", { ...email, note: "Brevo says: no." }),
    ),
  ).toEqual([
    "Post 2 is a draft in Buffer: Ads, version 3",
    "Post 2 is scheduled in Buffer: Ads, version 3",
    "Post 2 may have reached Buffer: Ads, version 3Look in Buffer first.",
    "Email 1 is a draft in Brevo: Ads, version 3",
    "Email 1 was not sent to Brevo: Ads, version 3Brevo says: no.",
  ]);
});

it("says where a copy is from, and what the archive did", async () => {
  expect(
    await told(
      entry("created", { copy_of: "Summer 2025" }),
      entry("brief_changed", { fields: ["brand"] }),
      entry("archived"),
      entry("unarchived"),
    ),
  ).toEqual([
    'Created as a copy of "Summer 2025"',
    "Changed: brand",
    "Moved to the archive",
    "Brought back from the archive",
  ]);
});

it("names the file of an import once", async () => {
  expect(
    await told(
      entry("results_imported", { note: "week 1.csv" }),
      entry("import_deleted", { note: "<b>.csv" }),
    ),
  ).toEqual(["Results imported: week 1.csv", "Import deleted: <b>.csv"]);
});

it("names a source once", async () => {
  const note = "Interview";
  expect(
    await told(
      entry("source_added", { note }),
      entry("source_changed", { note }),
      entry("source_removed", { note }),
    ),
  ).toEqual(["Source added: Interview", "Source changed: Interview", "Source removed: Interview"]);
});

it("tells what a run brought back from what a person restored", async () => {
  const text = { item_id: "itm-1", version: 3 };
  expect(
    await told(
      entry("text_restored", text),
      entry("text_restored", { ...text, by: "program", run_id: "run-2" }),
    ),
  ).toEqual(["Restored: Ads, version 3", "Brought back by a run: Ads, version 3"]);
});

it("says what was asked for in one text, in the words of the person", async () => {
  const text = { item_id: "itm-1", version: 3, note: "Shorter" };
  expect(
    await told(
      entry("run_started", { run_id: "run-2", item_id: "itm-1" }),
      entry("text_refined", { ...text, by: "program", run_id: "run-2" }),
      entry("text_picked", { ...text, run_id: "run-3" }),
    ),
  ).toEqual([
    "Run started, only for: Ads",
    "Changed on request: Ads, version 3Shorter",
    "Picked from options: Ads, version 3Shorter",
  ]);
});

it("names the old value of a fact only if it was another", async () => {
  const price = { fact: "Price" };
  expect(
    await told(
      entry("fact_added", { ...price, after: "29 EUR" }),
      entry("fact_added", { ...price, before: "29 EUR", after: "35 EUR" }),
      entry("fact_changed", { ...price, before: "35 EUR", after: "35 EUR" }),
      entry("fact_changed", { ...price, before: "35 EUR", after: "39 EUR" }),
      entry("fact_removed", { ...price, before: "39 EUR" }),
    ),
  ).toEqual([
    "Fact added: Price, 29 EUR",
    "Fact added: Price, from 29 EUR to 35 EUR",
    "Fact changed: Price, 35 EUR",
    "Fact changed: Price, from 35 EUR to 39 EUR",
    "Fact removed: Price, 39 EUR",
  ]);
});

it("keeps the reason of a launch with the points that were open", async () => {
  expect(
    await told(
      entry("status_changed", { status: "planned", by: "program" }),
      entry("status_changed", { status: "active", open_points: 0 }),
      entry("status_changed", { status: "active", open_points: 2, note: "We open today" }),
    ),
  ).toEqual([
    "Status set to Planned",
    "Status set to Active with no open points",
    "Status set to Active with 2 open pointsWe open today",
  ]);
});

it("quotes a person, and not the program", async () => {
  open([
    entry("text_corrected", { item_id: "itm-1", version: 3, note: "Price: 29 EUR is now 35 EUR" }),
    entry("text_edited", { item_id: "itm-1", version: 2, note: "Shorter opening" }),
  ]);
  expect((await screen.findByText("Shorter opening")).tagName).toBe("BLOCKQUOTE");
  expect(screen.getByText("Price: 29 EUR is now 35 EUR").tagName).toBe("P");
});

it("opens the run and the version that an entry is about", async () => {
  open([
    entry("text_edited", { item_id: "itm-1", version: 3 }),
    entry("text_edited", { item_id: "itm-1", version: 2 }),
    entry("run_started", { run_id: "run-1" }),
  ]);
  const address = async (name: string) =>
    (await screen.findByRole("link", { name })).getAttribute("href");
  expect(await address("Ads, version 3")).toBe("/campaigns/cmp-1/content/itm-1");
  expect(await address("Ads, version 2")).toBe("/campaigns/cmp-1/content/itm-1?version=2");
  expect(await address("Run started")).toBe("/runs/run-1");
});

it("adds the next page below the first one", async () => {
  const { user, answers } = open([entry("run_started", { run_id: "run-1" })], 7);
  answers["GET /campaigns/cmp-1/activity?before=7"] = [
    200,
    { entries: [entry("created")], next: null },
  ];
  await user.click(await screen.findByRole("button", { name: "Show more" }));
  await screen.findByText("Campaign created");
  screen.getByRole("link", { name: "Run started" });
  expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
});

it("says so when a campaign from an earlier release has no entry yet", async () => {
  open([]);
  await screen.findByText(/^Nothing is recorded yet/);
});

it("says that the history could not be loaded, and asks again", async () => {
  const { user, answers } = open([]);
  answers["GET /campaigns/cmp-1/activity"] = [400, refusal("bad", "The server is busy.")];
  await screen.findByText("The history could not be loaded");
  answers["GET /campaigns/cmp-1/activity"] = [200, { entries: [entry("created")], next: null }];
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Campaign created");
});
