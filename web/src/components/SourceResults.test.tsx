import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Campaign } from "../api/client";
import type { Metric, ResultMetrics, Results, Target, TextComparison, TextResult } from "../api/results";
import type { Source, VisitsPreview } from "../api/resultSources";
import { type Answers, openPage, refusal } from "../pages/open-page";
import { EMAILS, SESSION, campaignWith, contentOf } from "../test-content";

const CAMPAIGN: Campaign = {
  ...campaignWith(contentOf(EMAILS)),
  dates: { start: "2026-12-01", end: null },
};
const GOOGLE: Source = {
  id: "ga4",
  name: "Google Analytics",
  counts: "visits",
  problem: null,
};
const NONE = {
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
};
const site = (name: string, visits: number, events: number): ResultMetrics => ({
  ...NONE,
  name,
  visits,
  key_events: events,
  key_events_per_visit: events / visits,
});
const text = (number: number, visits: number, events: number): TextResult => ({
  tag: `ads-${number}-v1`,
  content_id: "itm-1",
  version: 1,
  number,
  kind: "ad",
  channel: "Facebook",
  label: `Headline ${number}`,
  metrics: site(`Headline ${number}`, visits, events),
});
const SEEN: VisitsPreview = {
  counts: "visits",
  first_day: "2026-12-01",
  last_day: "2026-12-29",
  time_zone: "Europe/Rome",
  link_names: ["summer"],
  rows: 3,
  channels: [site("Email", 10, 1), site("Facebook", 30, 9)],
  total: site("Total", 40, 10),
  texts: [text(1, 30, 9)],
  left_out: [
    { reason: "unknown_text", visits: 4, names: ["ads-7-v1"] },
    { reason: "other_campaign", visits: 1, names: ["winter"] },
  ],
  limits: [
    { kind: "sampled", share: 0.5 },
    { kind: "unfinished", day: "2026-12-28" },
  ],
  replaced: 0,
  same_as: null,
  namesakes: [],
  shared: false,
  fingerprint: "print-1",
};
const EMPTY: Results = {
  imports: [],
  channels: [],
  total: null,
  overlaps: [],
  days: [],
  texts: [],
  unknown_tags: [],
  unknown_rows: 0,
  targets: [],
  tests: [],
  limits: [],
};
const SAVED: Results = {
  ...EMPTY,
  imports: [
    {
      id: "imp-1",
      campaign_id: "cmp-1",
      number: 1,
      name: "Google Analytics",
      source: "ga4",
      rows: 3,
      counted: 3,
      skipped: 0,
      first_day: "2026-12-01",
      last_day: "2026-12-29",
      limits: SEEN.limits,
      link_names: ["summer"],
      created_at: "2026-12-30T10:00:00Z",
    },
  ],
  channels: SEEN.channels,
  total: SEEN.total,
  texts: [text(1, 30, 9), text(2, 30, 3)],
  limits: [{ source: "ga4", name: "Google Analytics", limits: [{ kind: "sampled", share: 0.5 }] }],
};
const PAGE = "/campaigns/cmp-1/results";
const PREVIEW = "POST /campaigns/cmp-1/results/sources/ga4/preview";
const IMPORTS = "POST /campaigns/cmp-1/results/sources/ga4/imports";
const DAYS = { first_day: "2026-12-01", last_day: "2026-12-29" };

const ANSWERS: Answers = {
  "GET /campaigns/cmp-1": [200, CAMPAIGN],
  "GET /campaigns/cmp-1/results": [200, EMPTY],
  "GET /campaigns/cmp-1/links": [200, { landing_url: "", links: [] }],
  "GET /results/sources": [200, [GOOGLE]],
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 30, 12) });
});
afterEach(() => {
  vi.useRealTimers();
});

/** Opens the page and asks for the usual days. */
async function ask(answer: [number, unknown], changes: Answers = {}) {
  const page = openPage(PAGE, { ...ANSWERS, [PREVIEW]: answer, ...changes });
  await page.user.click(await screen.findByRole("button", { name: "Get results from Google Analytics" }));
  return page;
}
const checked = () => screen.findByRole("region", { name: "Check Google Analytics" });

it("shows nothing of a service that is not set up", async () => {
  openPage(PAGE, { ...ANSWERS, "GET /results/sources": [200, []] });
  await screen.findByLabelText("CSV file");
  expect(screen.queryByRole("button", { name: /^Get results/ })).toBeNull();
  expect(screen.queryByText(/Google/)).toBeNull();
  const numbers = within(screen.getByLabelText("Number")).getAllByRole("option");
  expect(numbers.map((option) => option.textContent)).not.toContain("Visits");
});

it("keeps the numbers, but asks for no new ones, once the role only reads", async () => {
  const { user, answers } = openPage(PAGE, {
    ...ANSWERS,
    "GET /campaigns/cmp-1/results": [200, SAVED],
    [PREVIEW]: [403, refusal("forbidden", "A viewer can read everything, but not change it.")],
  });
  const button = await screen.findByRole("button", { name: /^Get results/ });
  answers["GET /session"] = [200, { ...SESSION, permissions: ["read"] }];
  await user.click(button);
  await waitFor(() =>
    expect(screen.queryByRole("region", { name: "Google Analytics" })).toBeNull(),
  );
  within(screen.getByRole("region", { name: "Imports" })).getByText(/Google Analytics/);
  expect(screen.queryByRole("button", { name: /^(Get results|Save|Delete)/ })).toBeNull();
});

it("asks for the days since the start, and saves only what was accepted", async () => {
  const { user, sent, answers } = await ask([200, SEEN]);
  const check = await checked();
  expect(document.activeElement?.textContent).toBe("Check Google Analytics");
  expect(sent).toEqual([[PREVIEW, { ...DAYS, link_names: [] }]]);
  expect(within(check).getByText(/^3 rows, .*: 40 visits and 10 key events\./)).toBeTruthy();
  expect(within(check).getByText(/time zone Europe\/Rome/)).toBeTruthy();
  expect(within(check).getByText("5 visits are left out")).toBeTruthy();
  expect(within(check).getByText(/^4 visits: .* not in this campaign, ads-7-v1\.$/)).toBeTruthy();
  expect(within(check).getByText(/^1 visit: .* another campaign, winter\.$/)).toBeTruthy();
  expect(within(check).getByText("They are an estimate from 50% of the data.")).toBeTruthy();
  expect(within(check).queryByText(/uses this server/)).toBeNull();
  // A service that counts visits says nothing about impressions or money.
  const channels = within(check).getByRole("region", { name: "Channels in Google Analytics" });
  expect(within(channels).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
    "Channel",
    "Visits",
    "Key events",
    "Key events per visit",
  ]);

  answers[IMPORTS] = [201, SAVED];
  answers["GET /campaigns/cmp-1/results"] = [200, SAVED];
  await user.click(within(check).getByRole("button", { name: "Save 3 rows" }));
  expect(await screen.findByText("3 rows of Google Analytics saved.")).toBeTruthy();
  expect(sent.at(-1)).toEqual([IMPORTS, { ...DAYS, link_names: [], fingerprint: "print-1" }]);
  expect(screen.queryByRole("region", { name: "Check Google Analytics" })).toBeNull();
  await waitFor(() => expect(document.activeElement?.textContent).toBe("By channel"));
});

it("does not ask for days in the wrong order", async () => {
  const { user, sent } = openPage(PAGE, ANSWERS);
  const last = await screen.findByLabelText("To");
  await user.clear(last);
  await user.type(last, "2026-11-01");
  await user.click(screen.getByRole("button", { name: /^Get results/ }));
  expect(screen.getByText("This is before the first day")).toBeTruthy();
  expect(sent).toEqual([]);
});

it("says why there is no answer, and asks again", async () => {
  const { user, answers } = await ask([502, refusal("source_failed", "The quota is used up.")]);
  expect(await screen.findByText("The quota is used up.")).toBeTruthy();
  answers[PREVIEW] = [200, SEEN];
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await checked()).toBeTruthy();
  expect(screen.queryByText("The quota is used up.")).toBeNull();
});

it("explains an answer without a visit, and looks for an earlier name", async () => {
  const { user, sent } = await ask([
    200,
    { ...SEEN, rows: 0, channels: [], total: null, texts: [], left_out: [], limits: [] },
  ]);
  const check = await checked();
  expect(within(check).getByText(/^No visit came through a link of a text/)).toBeTruthy();
  expect(within(check).getByText(/one or two days/)).toBeTruthy();
  expect(within(check).queryByRole("button", { name: /^Save/ })).toBeNull();
  await user.click(within(check).getByText("Name in the links: summer"));
  await user.type(within(check).getByLabelText("Names in utm_campaign"), ", spring");
  await user.click(within(check).getByRole("button", { name: "Get results for these names" }));
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]).toEqual([PREVIEW, { ...DAYS, link_names: ["summer", "spring"] }]);
  await user.click(within(await checked()).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("region", { name: "Check Google Analytics" })).toBeNull();
});

it("does not save the same numbers twice, and says which campaign cannot be told apart", async () => {
  await ask([200, { ...SEEN, same_as: SAVED.imports[0], replaced: 3, namesakes: ["Summer!"] }]);
  const check = await checked();
  expect(within(check).getByText("These numbers are here already")).toBeTruthy();
  expect(within(check).getByText(/^The visits of Summer! cannot be told apart/)).toBeTruthy();
  expect(within(check).queryByText(/replaced/)).toBeNull();
  expect(within(check).queryByRole("button", { name: /^Save/ })).toBeNull();
});

it("says that links of other people count too if they use the same server", async () => {
  await ask([200, { ...SEEN, shared: true }]);
  expect(
    within(await checked()).getByText(
      /^Everyone who uses this server reads the same property of Google Analytics, so .* count/,
    ),
  ).toBeTruthy();
});

it("saves nothing if the numbers are others by now, and gets the new ones", async () => {
  const { user, answers } = await ask([200, { ...SEEN, replaced: 2 }], {
    [IMPORTS]: [409, refusal("conflict", "Google Analytics has other numbers now.")],
  });
  const check = await checked();
  expect(within(check).getByText("2 earlier rows are replaced")).toBeTruthy();
  await user.click(within(check).getByRole("button", { name: "Save 3 rows" }));
  expect(await screen.findByText("Google Analytics has other numbers now.")).toBeTruthy();
  answers[PREVIEW] = [200, { ...SEEN, rows: 4 }];
  await user.click(screen.getByRole("button", { name: "Get the results again" }));
  expect(await screen.findByRole("button", { name: "Save 4 rows" })).toBeTruthy();
  expect(screen.queryByText("Nothing was saved")).toBeNull();
});

it("says what is wrong with the settings instead of asking", async () => {
  const broken = { ...GOOGLE, problem: "CF_GA4_KEY_FILE is missing." };
  openPage(PAGE, { ...ANSWERS, "GET /results/sources": [200, [broken]] });
  expect(await screen.findByText("Google Analytics cannot be asked")).toBeTruthy();
  expect(screen.getByText("CF_GA4_KEY_FILE is missing.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Get results/ })).toBeNull();
});

it("keeps what limits the numbers beside them, and compares texts by key events", async () => {
  const side = (index: 0 | 1) => {
    const shown = index === 0 ? text(1, 30, 9) : text(2, 30, 3);
    const { visits, key_events: hits, key_events_per_visit: share } = shown.metrics;
    return { text: shown, hits, base: visits, share };
  };
  const compared: TextComparison = {
    rate: "key_event",
    lift: 0.2,
    first: side(0),
    second: side(1),
    needed: 20,
    state: "first",
    p_value: 0.04,
  };
  const { user } = openPage(PAGE, {
    ...ANSWERS,
    "GET /campaigns/cmp-1/results": [200, SAVED],
    "GET /campaigns/cmp-1/results/compare?first=ads-1-v1&second=ads-2-v1&rate=key_event&lift=0.2":
      [200, compared],
  });
  expect(await screen.findByText(/from Google Analytics\. Only these numbers/)).toBeTruthy();
  expect(screen.getByText("They are an estimate from 50% of the data.")).toBeTruthy();
  expect(screen.getByText(/^Visits and key events were counted on your website\.$/)).toBeTruthy();
  expect(screen.queryByText(/currency/)).toBeNull();
  expect(
    await screen.findByText("Facebook ad 1, version 1 has more key events per visit"),
  ).toBeTruthy();
  expect(screen.getByText("0.30", { selector: "strong" })).toBeTruthy();
  expect(screen.getByText(/more than one key event/)).toBeTruthy();
  const by = within(screen.getByLabelText("By")).getAllByRole("option");
  expect(by.map((option) => option.textContent)).toEqual(["key events per visit"]);
  // Every answer has the same name, so the button to delete one names its days.
  await user.click(screen.getByRole("button", { name: /^Delete Google Analytics, .*2026/ }));
  expect(screen.getByRole("heading", { name: /^Delete Google Analytics, .*2026.*\?$/ })).toBeTruthy();
});

it("does not call a goal missed while there can be more", async () => {
  const goal = (metric: Metric, target: number, known: number, state: Target["state"]): Target => ({
    metric,
    target,
    at_most: false,
    measured: null,
    state,
    known,
    missing: [],
  });
  const targets = [goal("visits", 5000, 1039, "no_data"), goal("key_events", 40, 48, "met")];
  openPage(PAGE, { ...ANSWERS, "GET /campaigns/cmp-1/results": [200, { ...SAVED, targets }] });
  const visits = await screen.findByRole("row", { name: /^Visits at least 5,000/ });
  expect(within(visits).getByText("Undecided")).toBeTruthy();
  expect(within(visits).getByText("At least 1,039")).toBeTruthy();
  expect(within(visits).getByText("Some can be missing")).toBeTruthy();
  const events = screen.getByRole("row", { name: /^Key events at least 40/ });
  expect(within(events).getByText("Reached")).toBeTruthy();
  expect(within(events).getByText("At least 48")).toBeTruthy();
});

it("draws the visits, and says nothing about channels on days that have only visits", async () => {
  const day = (name: string, visits: number, channels: number) => ({
    ...site(name, visits, 0),
    clicks: channels > 0 ? 5 : null,
    channels,
  });
  const days = [day("2026-12-01", 3, 1), day("2026-12-02", 8, 0), day("2026-12-03", 6, 1)];
  const { user } = openPage(PAGE, {
    ...ANSWERS,
    "GET /campaigns/cmp-1/results": [200, { ...SAVED, days }],
  });
  await screen.findByRole("img", { name: /^Clicks from/ });
  expect(screen.queryByText(/fewer channels/)).toBeNull();
  await user.selectOptions(screen.getByLabelText("Day by day:"), "Visits");
  expect(screen.getByRole("img", { name: /^Visits from .*: between 3 and 8 on a day/ })).toBeTruthy();
});
