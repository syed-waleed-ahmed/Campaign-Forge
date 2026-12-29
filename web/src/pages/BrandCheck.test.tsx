import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { BrandCheck, BrandDraft } from "../api/brands";
import type { Campaign } from "../api/client";
import { brokenRules, placesByText } from "../lib/brand";
import { CAMPAIGN, open, serve } from "../test-manage";

const WITH_BRAND: Campaign = { ...CAMPAIGN, brand: { id: "ecosip", name: "EcoSip" } };
const place = (path: string, quote = "") => ({
  content_id: "itm-1",
  title: "Email sequence",
  path,
  quote,
});
const CHECK: BrandCheck = {
  brand: { id: "ecosip", name: "EcoSip" },
  rules: [
    {
      kind: "disclaimer",
      rule: "Hand wash only.",
      where: "every email",
      status: "broken",
      places: [place("emails.0"), place("emails.2")],
    },
    { kind: "banned_term", rule: "cheap", where: "", status: "kept", places: [] },
    { kind: "preferred_term", rule: "every day", where: "", status: "unused", places: [] },
  ],
  verdict: null,
  can_check: true,
  running: false,
  problem: null,
  expected_calls: 1,
};
const VERDICT: NonNullable<BrandCheck["verdict"]> = {
  rules: [
    { kind: "always", rule: "Say what it does.", kept: true, reason: "Every email opens with it." },
    { kind: "never", rule: "Jokes", kept: false, reason: "Email 2 ends with one." },
    { kind: "never", rule: "Long sentences", kept: null, reason: "" },
  ],
  voice: 4,
  notes: ["Plain and warm."],
  texts: ["Email sequence"],
  checked_at: "2026-07-01T10:00:00Z",
  simulated: false,
  changed: ["Email sequence"],
  brand_changed: true,
};
const ADDRESS = "/campaigns/cmp-1/content/brand-check";
const row = (name: RegExp) => within(screen.getByRole("row", { name }));

it("shows every rule with its result and the places", async () => {
  serve({
    "GET /campaigns/cmp-1": [200, WITH_BRAND],
    "GET /campaigns/cmp-1/brand-check": [200, CHECK],
  });
  open(ADDRESS);
  await screen.findByRole("heading", { name: "Brand check: EcoSip" });
  const sentence = row(/Hand wash only/);
  expect(sentence.getByText("Required in every email")).toBeTruthy();
  expect(sentence.getByText("Missing")).toBeTruthy();
  const text = sentence.getByRole("link", { name: "Email sequence" });
  expect(text.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-1");
  expect(text.parentElement?.textContent).toBe("Email sequence, email 1 and email 3");
  expect(row(/cheap/).getByText("In no text")).toBeTruthy();
  expect(row(/every day/).getByText("Not used")).toBeTruthy();
  expect(screen.getByText(/That has not been done for this campaign/)).toBeTruthy();
});

it("asks a model on request, and says what its answer does not know", async () => {
  const server = serve({
    "GET /campaigns/cmp-1": [200, WITH_BRAND],
    "GET /campaigns/cmp-1/brand-check": [200, CHECK],
    "POST /campaigns/cmp-1/brand-check": [202, { ...CHECK, running: true }],
  });
  const { user } = open(ADDRESS);
  const start = await screen.findByRole("button", { name: "Check now (1 model call)" });
  server.answers["GET /campaigns/cmp-1/brand-check"] = [200, { ...CHECK, verdict: VERDICT }];
  await user.click(start);
  expect(await screen.findByRole("button", { name: "Checking..." })).toBeTruthy();
  await screen.findByRole("button", { name: "Check again (1 model call)" }, { timeout: 3000 });
  expect(row(/Say what it does/).getByText("Kept")).toBeTruthy();
  expect(row(/Jokes/).getByText("Not kept")).toBeTruthy();
  expect(row(/Jokes/).getByText("Email 2 ends with one.")).toBeTruthy();
  expect(row(/Long sentences/).getByText("Not judged")).toBeTruthy();
  expect(
    screen.getByText(/The email sequence and the brand have changed since/),
  ).toBeTruthy();
});

it("shows no verdict of the offline demo", async () => {
  const rules = VERDICT.rules.map((rule) => ({ ...rule, kept: null, reason: "" }));
  const verdict = { ...VERDICT, rules, voice: null, notes: [], simulated: true };
  serve({
    "GET /campaigns/cmp-1": [200, WITH_BRAND],
    "GET /campaigns/cmp-1/brand-check": [200, { ...CHECK, verdict }],
  });
  open(ADDRESS);
  await screen.findByText("A model judges them. The offline demo does not.");
  expect(screen.getByText("Simulated")).toBeTruthy();
  expect(screen.getAllByText("Not judged")).toHaveLength(3);
  expect(screen.queryByText(/^Voice:|Judged by a model|changed since/)).toBeNull();
});

it("says why the last check has no result", async () => {
  serve({
    "GET /campaigns/cmp-1": [200, WITH_BRAND],
    "GET /campaigns/cmp-1/brand-check": [
      200,
      { ...CHECK, can_check: false, problem: "The provider did not answer." },
    ],
  });
  open(ADDRESS);
  expect((await screen.findByRole("alert")).textContent).toContain("The provider did not answer.");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: /Check now/ }).disabled).toBe(true);
});

it.each([
  [null, "This campaign has no brand"],
  [{ id: "ecosip", name: null }, "The brand of this campaign was deleted"],
])("needs a brand (%o)", async (brand, heading) => {
  serve({
    "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, brand }],
    "GET /campaigns/cmp-1/brand-check": [200, { ...CHECK, brand, rules: [] }],
    "GET /campaigns/cmp-1/plan": [409, { error: { type: "conflict", message: "Refused." } }],
  });
  open(ADDRESS);
  expect(await screen.findByRole("heading", { name: heading })).toBeTruthy();
});

it("makes no plan with a deleted brand", async () => {
  const server = serve({
    "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, brand: { id: "ecosip", name: null } }],
  });
  open("/campaigns/cmp-1/plan");
  await screen.findByRole("heading", { name: "The brand of this campaign was deleted" });
  expect(screen.getByRole("link", { name: "Open the brief" })).toBeTruthy();
  expect(server.asked).not.toContain("GET /campaigns/cmp-1/plan");
});

it("has the result in one line below the texts, also for a text that is new", async () => {
  const [text] = CAMPAIGN.content;
  const run = {
    id: "run-1",
    status: "running" as const,
    running: true,
    reason: null,
    error: null,
    resume_after: null,
    can_resume: false,
    can_cancel: true,
    simulated: false,
    started_at: "2026-07-01T10:00:00Z",
    llm_calls: 1,
    total_tokens: 10,
    usage_complete: true,
    texts: [] as string[],
    steps: [],
  };
  const server = serve({
    "GET /campaigns/cmp-1": [200, { ...WITH_BRAND, run }],
    "GET /campaigns/cmp-1/run": [200, run],
    "GET /campaigns/cmp-1/brand-check": [200, CHECK],
  });
  open("/campaigns/cmp-1/content");
  expect(await screen.findByText("1 rule of EcoSip is not kept.")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Brand check" }).getAttribute("href")).toBe(ADDRESS);
  // The run writes a better version.
  server.answers["GET /campaigns/cmp-1/brand-check"] = [200, { ...CHECK, rules: [] }];
  const written = { ...run, texts: ["email"] };
  server.answers["GET /campaigns/cmp-1/run"] = [200, written];
  server.answers["GET /campaigns/cmp-1"] = [
    200,
    { ...WITH_BRAND, run: written, content: [{ ...text, version: 2 }] },
  ];
  await screen.findByText("No rule of EcoSip is known to be broken.", undefined, { timeout: 4000 });
  expect(brokenRules({ ...CHECK, verdict: VERDICT })).toBe(2);
});

it("puts the places of one text together", () => {
  const other = { ...place(""), content_id: "itm-2", title: "Core copy" };
  expect(placesByText([place("emails.0.body"), place("emails.0.body"), other])).toEqual([
    { id: "itm-1", title: "Email sequence", fields: "email 1, body" },
    { id: "itm-2", title: "Core copy", fields: "" },
  ]);
});

// ------------------------------------------------------------------ A draft from a website
const DRAFT: BrandDraft = {
  id: "run-1",
  running: false,
  profile: { name: "Nordlys", voice: "Calm and short.", audience: "", visual_style: "" },
  source: "https://nordlys.example/about",
  cut: "",
  problem: null,
  simulated: false,
};

it("fills the form from a website and saves nothing", async () => {
  const server = serve({
    "POST /brands/drafts": [202, { ...DRAFT, running: true, profile: null }],
    "GET /brands/drafts/run-1": [200, DRAFT],
  });
  const { user } = open("/brands/new");
  await user.type(await screen.findByLabelText("Address"), "nordlys.example/about");
  await user.click(screen.getByRole("button", { name: "Write a draft" }));
  await screen.findByText(/Nothing is saved yet/, undefined, { timeout: 3000 });
  expect(screen.getByText(/A model wrote it from https:\/\/nordlys\.example\/about\./)).toBeTruthy();
  expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Nordlys");
  expect(server.sent("POST /brands/drafts")).toEqual({ url: "nordlys.example/about" });
  expect(server.asked).not.toContain("POST /brands");
});

it("asks before a draft replaces what was typed", async () => {
  serve({ "POST /brands/drafts": [202, DRAFT] });
  const { user } = open("/brands/new");
  await user.type(await screen.findByLabelText("Name"), "Mine");
  await user.type(screen.getByLabelText("Address"), "nordlys.example");
  await user.click(screen.getByRole("button", { name: "Write a draft" }));
  await user.click(await screen.findByRole("button", { name: "Keep mine" }));
  expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Mine");
  await user.click(screen.getByRole("button", { name: "Write a draft" }));
  await user.click(await screen.findByRole("button", { name: "Use the draft" }));
  expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("Nordlys");
});

it("says why there is no draft", async () => {
  const message = "This page cannot be read. Use the public address of a website.";
  const server = serve({
    "POST /brands/drafts": [400, { error: { type: "bad_request", message } }],
  });
  const { user } = open("/brands/new");
  await user.type(await screen.findByLabelText("Address"), "localhost");
  await user.click(screen.getByRole("button", { name: "Write a draft" }));
  expect(await screen.findByText(message)).toBeTruthy();
  server.answers["POST /brands/drafts"] = [202, { ...DRAFT, profile: null, problem: "No answer." }];
  await user.click(screen.getByRole("button", { name: "Write a draft" }));
  await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("No answer."));
});
