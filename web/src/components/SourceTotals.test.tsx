import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Import, Overlap, ResultMetrics, Results } from "../api/results";
import type { Counted, NotCounted, Source, TotalsPreview } from "../api/resultSources";
import { type Answers, openPage, refusal } from "../pages/open-page";
import { EMAILS, SESSION, campaignWith, contentOf } from "../test-content";

const BUFFER: Source = { id: "buffer", name: "Buffer", counts: "totals", problem: null };
const BREVO: Source = { id: "brevo", name: "Brevo", counts: "totals", problem: null };
const post = (number: number) => ({
  tag: `social-${number}-v1`,
  content_id: "itm-1",
  version: 1,
  number,
  kind: "post" as const,
  label: `Post about ${number}`,
  channel: "LinkedIn",
  account: "EcoSip on LinkedIn",
});
const counted = (number: number, values: Partial<Counted>): Counted => ({
  ...post(number),
  day: "2026-12-03",
  impressions: null,
  clicks: null,
  ...values,
});
const left = (number: number, reason: NotCounted["reason"], state = "", stays = false) => ({
  ...post(number),
  reason,
  state,
  stays,
});
const SEEN: TotalsPreview = {
  counts: "totals",
  rows: 2,
  counted: [
    counted(1, { impressions: 1500, clicks: 12 }),
    counted(2, { day: "2026-12-05", impressions: 40 }),
  ],
  left_out: [left(3, "not_out", "draft"), left(4, "not_out", "draft"), left(5, "gone", "", true)],
  more: 0,
  replaced: 0,
  same_as: null,
  dropped: [],
  overlaps: [],
  file_channels: [],
  incomplete: [],
  fingerprint: "print-1",
};
const BOTH: Overlap = {
  source: "buffer",
  service: "Buffer",
  channel: "LinkedIn",
  in_file: "LinkedIn",
  tags: [],
};
const metrics = (name: string, values: Partial<ResultMetrics> = {}): ResultMetrics => ({
  name,
  impressions: null,
  clicks: null,
  conversions: null,
  spend: null,
  revenue: null,
  ctr: null,
  cvr: null,
  cpc: null,
  cpa: null,
  roas: null,
  visits: null,
  key_events: null,
  key_events_per_visit: null,
  ...values,
});
const EMPTY: Results = {
  imports: [],
  overlaps: [],
  channels: [],
  total: null,
  days: [],
  texts: [],
  unknown_tags: [],
  unknown_rows: 0,
  targets: [],
  tests: [],
  limits: [],
};
const entry = (values: Partial<Import>): Import => ({
  id: "imp-1",
  campaign_id: "cmp-1",
  number: 1,
  name: "Buffer",
  source: "buffer",
  rows: 2,
  counted: 2,
  skipped: 0,
  first_day: "2026-12-03",
  last_day: "2026-12-05",
  limits: [],
  link_names: [],
  created_at: "2026-12-30T10:00:00Z",
  ...values,
});
const SAVED: Results = {
  ...EMPTY,
  imports: [entry({ id: "imp-2", number: 2 }), entry({ name: "ads.csv", source: "file" })],
  overlaps: [BOTH],
  channels: [metrics("Facebook", { clicks: 3 }), metrics("LinkedIn", { impressions: 1540 })],
  total: metrics("Total"),
};
const PAGE = "/campaigns/cmp-1/results";
const PREVIEW = "POST /campaigns/cmp-1/results/sources/buffer/preview";
const IMPORTS = "POST /campaigns/cmp-1/results/sources/buffer/imports";
const ANSWERS: Answers = {
  "GET /campaigns/cmp-1": [200, campaignWith(contentOf(EMAILS))],
  "GET /campaigns/cmp-1/results": [200, EMPTY],
  "GET /campaigns/cmp-1/links": [200, { landing_url: "", links: [] }],
  "GET /results/sources": [200, [BUFFER]],
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 30, 12) });
});
afterEach(() => {
  vi.useRealTimers();
});

/** Opens the page and asks Buffer. */
async function ask(seen: Partial<TotalsPreview>, changes: Answers = {}) {
  const page = openPage(PAGE, { ...ANSWERS, [PREVIEW]: [200, { ...SEEN, ...seen }], ...changes });
  await page.user.click(await screen.findByRole("button", { name: "Get results from Buffer" }));
  return { ...page, check: await screen.findByRole("region", { name: "Check Buffer" }) };
}

it("asks for no days, shows every post, and saves only what was accepted", async () => {
  const { user, sent, answers, check } = await ask({});
  expect(document.activeElement?.textContent).toBe("Check Buffer");
  expect(sent).toEqual([[PREVIEW, {}]]);
  expect(screen.queryByLabelText("From")).toBeNull();
  expect(within(check).getByText(/^2 of 5 posts have numbers\./)).toBeTruthy();
  const table = within(check).getByRole("region", { name: "Posts in Buffer" });
  expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
    "Post",
    "Channel",
    "Day in UTC",
    "Impressions",
    "Clicks",
  ]);
  const first = within(table).getByRole("row", { name: /^Post 1, version 1/ });
  expect(within(first).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
    "LinkedInEcoSip on LinkedIn",
    expect.stringMatching(/3/),
    "1,500",
    "12",
  ]);
  // Nobody reported the clicks of the second one, so they are not 0.
  const second = within(table).getByRole("row", { name: /^Post 2, version 1/ });
  expect(within(second).getByText("no data")).toBeTruthy();
  expect(within(check).getByText(/^A dash: /)).toBeTruthy();

  answers[IMPORTS] = [201, SAVED];
  answers["GET /campaigns/cmp-1/results"] = [200, SAVED];
  await user.click(within(check).getByRole("button", { name: "Save 2 rows" }));
  expect(await screen.findByText("2 rows of Buffer saved.")).toBeTruthy();
  expect(sent.at(-1)).toEqual([IMPORTS, { fingerprint: "print-1" }]);
  expect(screen.queryByRole("region", { name: "Check Buffer" })).toBeNull();
  await waitFor(() => expect(document.activeElement?.textContent).toBe("By channel"));
});

it("names every post that is left out, with the reason", async () => {
  const { check } = await ask({ more: 7 });
  expect(within(check).getByText("3 posts are left out")).toBeTruthy();
  const reasons = within(check).getAllByRole("listitem").map((item) => item.textContent);
  expect(reasons).toEqual([
    "Still a draft in Buffer: post 3 (version 1, EcoSip on LinkedIn) and post 4 (version 1, EcoSip on LinkedIn).",
    "Not in Buffer any more: post 5 (version 1, EcoSip on LinkedIn). Its last saved number stays.",
  ]);
  const link = within(check).getByRole("link", { name: /^post 5/ });
  expect(link.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-1?version=1");
  expect(within(check).getByText(/^7 older posts were not asked about/)).toBeTruthy();
});

it("says what saving would change in the other numbers", async () => {
  const { check } = await ask({
    replaced: 3,
    dropped: [{ tag: "social-1-v1", label: "Post about 1", channel: "LinkedIn", day: "2026-12-01" }],
    overlaps: [BOTH, { ...BOTH, in_file: "Company page", tags: ["social-1-v1"] }],
    file_channels: ["LinkedIn", "Company page", "Newsletter"],
    incomplete: ["spend", "cpc"],
  });
  const notice = within(check).getByText("Some numbers may count twice").parentElement;
  expect(notice?.textContent).toMatch(/LinkedIn: a file and Buffer both have numbers for it\./);
  expect(notice?.textContent).toMatch(
    /Company page in a file and LinkedIn in Buffer: both have numbers for social-1-v1\./,
  );
  // Those that are named already are not named again.
  expect(within(check).getByText(/^Your files have numbers for Newsletter too\./)).toBeTruthy();
  expect(within(check).getByText("Some totals of the campaign will be empty")).toBeTruthy();
  expect(within(check).getByText(/^Spend and cost per click\./)).toBeTruthy();
  expect(within(check).getByText("1 saved number goes")).toBeTruthy();
  expect(within(check).getByText(/^Post about 1 \(LinkedIn, .*1.*\)$/)).toBeTruthy();
  expect(within(check).getByText("3 earlier rows are replaced")).toBeTruthy();
});

it("saves nothing if there is no number, or if it is here already", async () => {
  const { user, check } = await ask({ rows: 0, counted: [] });
  expect(within(check).getByText("None of 3 posts has numbers.")).toBeTruthy();
  expect(within(check).queryByRole("region", { name: "Posts in Buffer" })).toBeNull();
  expect(within(check).queryByRole("button", { name: /^Save/ })).toBeNull();
  await user.click(within(check).getByRole("button", { name: "Close" }));
  expect(document.activeElement?.textContent).toBe("Get results from Buffer");
});

it("does not offer to save the same numbers again", async () => {
  const { check } = await ask({ same_as: entry({}), replaced: 2 });
  expect(within(check).getByText("These numbers are here already")).toBeTruthy();
  expect(within(check).queryByText(/are replaced/)).toBeNull();
  expect(within(check).queryByRole("button", { name: /^Save/ })).toBeNull();
});

it("says that nothing was sent to a service", async () => {
  const { check } = await ask({ rows: 0, counted: [], left_out: [] });
  expect(within(check).getByText(/^This campaign has sent no post to Buffer/)).toBeTruthy();
});

it("shows only clicks for emails", async () => {
  const email = {
    ...counted(1, { clicks: 0 }),
    kind: "email" as const,
    tag: "email-1-v1",
    channel: "Email",
    account: "EcoSip <hello@ecosip.example>",
  };
  const seen = { ...SEEN, rows: 1, counted: [email], left_out: [] };
  const { user } = openPage(PAGE, {
    ...ANSWERS,
    "GET /results/sources": [200, [BUFFER, BREVO]],
    "POST /campaigns/cmp-1/results/sources/brevo/preview": [200, seen],
  });
  await user.click(await screen.findByRole("button", { name: "Get results from Brevo" }));
  const check = await screen.findByRole("region", { name: "Check Brevo" });
  expect(within(check).getByText(/^1 of 1 email has numbers\./)).toBeTruthy();
  const table = within(check).getByRole("region", { name: "Emails in Brevo" });
  expect(within(table).queryByRole("columnheader", { name: "Impressions" })).toBeNull();
  const row = within(table).getByRole("row", { name: /^Email 1, version 1/ });
  expect(within(row).getAllByRole("cell").at(-1)?.textContent).toBe("0");
  expect(within(check).queryByText(/^A dash: /)).toBeNull();
});

it("says why there is no answer, and asks again", async () => {
  const { user, answers, sent } = openPage(PAGE, {
    ...ANSWERS,
    [PREVIEW]: [429, refusal("rate_limited", "Buffer got 10 requests from you within an hour.")],
  });
  await user.click(await screen.findByRole("button", { name: "Get results from Buffer" }));
  expect(await screen.findByText("Buffer got 10 requests from you within an hour.")).toBeTruthy();
  answers[PREVIEW] = [200, SEEN];
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Check Buffer" })).toBeTruthy();
  expect(sent).toEqual([
    [PREVIEW, {}],
    [PREVIEW, {}],
  ]);
});

it("says on the page what the totals are, and where a file can have the same numbers", async () => {
  const { user } = openPage(PAGE, {
    ...ANSWERS,
    "GET /campaigns/cmp-1/results": [200, SAVED],
  });
  expect(await screen.findByText(/from 1 imported file and Buffer\./)).toBeTruthy();
  expect(screen.getByText("Some numbers may count twice")).toBeTruthy();
  expect(screen.getByText(/^The numbers of Buffer are totals since .* day, in UTC\.$/)).toBeTruthy();
  expect(screen.getByText(/In a file, write 0 where there was none\./).textContent).toMatch(
    /Buffer does not report every number/,
  );
  expect(screen.getByText(/same posts or emails, keep only one of the two\.$/)).toBeTruthy();
  // Buffer counts no visits, so no goal for them can be set.
  const numbers = within(screen.getByLabelText("Number")).getAllByRole("option");
  expect(numbers.map((option) => option.textContent)).not.toContain("Visits");
  // Two answers can be about the same days, so the time says which one it is.
  await user.click(screen.getByRole("button", { name: /^Delete Buffer, .*2026.*\d:\d\d/ }));
  expect(screen.getByRole("heading", { name: /^Delete Buffer, .*2026.*\d:\d\d.*\?$/ })).toBeTruthy();
});

it("shows a viewer the numbers, and who can do something about them", async () => {
  openPage(PAGE, {
    ...ANSWERS,
    "GET /session": [200, { ...SESSION, permissions: ["read"] }],
    "GET /campaigns/cmp-1/results": [200, SAVED],
  });
  expect(await screen.findByText(/from 1 imported file and Buffer\./)).toBeTruthy();
  expect(
    await screen.findByText(/same posts or emails, an editor can delete one of the two\.$/),
  ).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^(Get results|Save|Delete)/ })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Buffer" })).toBeNull();
});
