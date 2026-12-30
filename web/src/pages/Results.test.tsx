import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Campaign, Session } from "../api/client";
import type {
  Calendar,
  Import,
  Links,
  Preview,
  ResultMetrics,
  Results,
  Target,
  TextComparison,
  TextResult,
} from "../api/results";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";
import { NO_OPTIONS } from "../test-content";

const NOW = "2026-12-29T10:00:00Z";
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "full-campaign",
  status: "planned",
  revision: 1,
  brief: {
    ...NO_OPTIONS,
    product_name: "Bottle",
    product_description: "Steel",
    target_audience: "Commuters",
    goal: "Orders",
    tone: "Plain",
    channels: ["email"],
  },
  missing: [],
  duration_problem: null,
  skip_steps: [],
  brand: null,
  audience: null,
  dates: { start: null, end: null },
  run: null,
  content: [],
  created_at: NOW,
  updated_at: NOW,
  archived_at: null,
};
const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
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
const IMPORT: Import = {
  id: "imp-1",
  campaign_id: "cmp-1",
  number: 1,
  name: "week.csv",
  rows: 3,
  counted: 2,
  skipped: 1,
  source: "file",
  limits: [],
  link_names: [],
  first_day: "2026-12-31",
  last_day: "2027-01-02",
  created_at: NOW,
};
const text = (number: number, clicks: number) => ({
  tag: `ads-${number}-v1`,
  content_id: "itm-1",
  version: 1,
  number,
  kind: "ad" as const,
  channel: "Facebook",
  label: `Headline ${number}`,
  metrics: metrics(`Headline ${number}`, { impressions: 1000, clicks }),
});
const FULL: Results = {
  ...EMPTY,
  imports: [IMPORT],
  channels: [
    metrics("Email", { clicks: 0 }),
    metrics("Facebook", { impressions: 1000, clicks: 20, ctr: 0.02 }),
  ],
  total: metrics("Total", { clicks: 20 }),
  days: [
    { ...metrics("2026-12-31", { clicks: 5 }), channels: 2 },
    { ...metrics("2027-01-02", { clicks: 15 }), channels: 2 },
  ],
  texts: [text(1, 20), text(2, 30)],
};
const PREVIEW: Preview = {
  columns: [
    { field: "day", header: "Day" },
    { field: "channel", header: "Source" },
    { field: "clicks", header: "Clicks" },
  ],
  missing: ["impressions", "conversions", "spend", "revenue"],
  unused: ["Colour"],
  rows: 2,
  first_day: "2026-12-31",
  last_day: "2027-01-02",
  channels: [metrics("Email", { clicks: 5 })],
  total: metrics("Total", { clicks: 5 }),
  skipped: 1,
  skipped_rows: [{ line: 3, reason: "the day cannot be read: soon" }],
  replaced: 0,
  same_as: null,
  overlaps: [],
  matched: 0,
  unknown_tags: [],
};
const LINKS: Links = { landing_url: "", links: [] };

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
let sent: { address: string; body: unknown }[];
const refusal = (type: string, message: string, details: string[] = []) => ({
  error: { type, message, details },
});

beforeEach(() => {
  sent = [];
  answers = {
    "GET /session": [200, SESSION],
    "GET /campaigns/cmp-1": [200, CAMPAIGN],
    "GET /campaigns/cmp-1/results": [200, EMPTY],
    "GET /campaigns/cmp-1/links": [200, LINKS],
    "GET /results/sources": [200, []],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const address = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      sent.push({ address, body: options.body });
      const [status, body] = answers[address] ?? [404, refusal("not_found", `No ${address}`)];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

function open(page: string) {
  const router = createMemoryRouter(routes, { initialEntries: [`/campaigns/cmp-1/${page}`] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const file = (name = "week.csv") => new File(["Day,Source\n"], name, { type: "text/csv" });
const table = (name: string) => screen.findByRole("region", { name });

it("says before a file is saved that a service has numbers for its channel", async () => {
  const overlap = {
    source: "brevo",
    service: "Brevo",
    channel: "Email",
    in_file: "email",
    tags: ["email-1-v1"],
  };
  answers["POST /campaigns/cmp-1/results/preview"] = [200, { ...PREVIEW, overlaps: [overlap] }];
  const user = open("results");
  await user.upload(await screen.findByLabelText("CSV file"), file());
  const check = await screen.findByRole("region", { name: "Check week.csv" });
  expect(within(check).getByText("Some numbers may count twice")).toBeTruthy();
  expect(
    within(check).getByText("Email: a file and Brevo both have numbers for email-1-v1."),
  ).toBeTruthy();
  // It is a notice. Only a person knows if the file has the same emails.
  expect(within(check).getByRole("button", { name: "Save 2 rows" })).toBeTruthy();
});

it("says that there is no data and what to import", async () => {
  open("results");
  expect(await screen.findByRole("heading", { name: "No results yet" })).toBeTruthy();
  expect(screen.getByText(/one row for each day and channel/)).toBeTruthy();
  const example = [...document.querySelectorAll(".example > span")].map((row) => row.textContent);
  expect(example).toEqual([
    "Day,Channel,utm_content,Impressions,Clicks,Spend",
    "2026-12-29,Facebook,ads-1-v1,1200,31,14.50",
  ]);
  expect(screen.queryByRole("heading", { name: "By text" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Size of a test" })).toBeNull();
});

it("saves a file only after it was shown", async () => {
  const user = open("results");
  answers["POST /campaigns/cmp-1/results/preview"] = [200, PREVIEW];
  await user.upload(await screen.findByLabelText("CSV file"), file());
  const check = await screen.findByRole("region", { name: "Check week.csv" });
  expect(document.activeElement?.textContent).toBe("Check week.csv");
  expect(within(check).getByText("Line 3: the day cannot be read: soon")).toBeTruthy();
  expect(within(check).getByText(/Not in the file: impressions, conversions, spend and revenue/)).toBeTruthy();
  expect(sent.some(({ address }) => address.includes("/imports"))).toBe(false);

  answers["POST /campaigns/cmp-1/results/imports?name=week.csv"] = [201, FULL];
  await user.click(within(check).getByRole("button", { name: "Save 2 rows" }));
  expect(await screen.findByText("2 rows of week.csv saved.")).toBeTruthy();
  await waitFor(() => expect(document.activeElement?.textContent).toBe("By channel"));
  expect(screen.queryByRole("region", { name: "Check week.csv" })).toBeNull();
  const body = sent.find(({ address }) => address.startsWith("POST") && address.includes("/imports"));
  expect(body?.body).toBeInstanceOf(Blob);
});

it("asks how to read a date only when the file leaves it open", async () => {
  const user = open("results");
  answers["POST /campaigns/cmp-1/results/preview"] = [
    422,
    refusal("ambiguous_dates", "Two ways", ["03/04/2026"]),
  ];
  answers["POST /campaigns/cmp-1/results/preview?day_first=true"] = [200, PREVIEW];
  await user.upload(await screen.findByLabelText("CSV file"), file());
  expect(await screen.findByText("Which day is 03/04/2026?")).toBeTruthy();
  const april = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
  await user.click(
    screen.getByRole("button", { name: april.format(new Date("2026-04-03T00:00:00Z")) }),
  );
  expect(await screen.findByRole("region", { name: "Check week.csv" })).toBeTruthy();
  // The answer goes with the file when it is saved.
  await user.click(screen.getByRole("button", { name: "Save 2 rows" }));
  expect(sent.at(-1)?.address).toContain("name=week.csv&day_first=true");
});

it("does not offer to save what is there already", async () => {
  const user = open("results");
  answers["POST /campaigns/cmp-1/results/preview"] = [200, { ...PREVIEW, same_as: IMPORT }];
  await user.upload(await screen.findByLabelText("CSV file"), file());
  expect(await screen.findByText("These numbers are here already")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Save/ })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("region", { name: "Check week.csv" })).toBeNull();
});

it("says why a file cannot be imported, and takes another one", async () => {
  const user = open("results");
  answers["POST /campaigns/cmp-1/results/preview"] = [422, refusal("unreadable_file", "No date.")];
  await user.upload(await screen.findByLabelText("CSV file"), file());
  expect(await screen.findByText("No date.")).toBeTruthy();
  answers["POST /campaigns/cmp-1/results/preview"] = [200, PREVIEW];
  await user.upload(screen.getByLabelText("CSV file"), file("other.csv"));
  expect(await screen.findByRole("region", { name: "Check other.csv" })).toBeTruthy();
  expect(screen.queryByText("No date.")).toBeNull();
});

it("shows a number that nobody measured as missing and not as 0", async () => {
  answers["GET /campaigns/cmp-1/results"] = [200, FULL];
  open("results");
  const channels = await table("Results by channel");
  const email = within(channels).getByRole("row", { name: /^Email/ });
  const cells = within(email).getAllByRole("cell").map((cell) => cell.textContent);
  expect(cells.slice(0, 3)).toEqual(["-no data", "0", "-no data"]);
  const total = within(channels).getByRole("row", { name: /^Total/ });
  expect(within(total).getByText("20")).toBeTruthy();
});

it("draws days that follow each other as a line, and a lonely one as a dot", async () => {
  answers["GET /campaigns/cmp-1/results"] = [200, FULL];
  const user = open("results");
  const chart = await screen.findByRole("img", { name: /^Clicks from .*: between 5 and 15 on a day/ });
  // New Year's Day has no row, so nothing connects its neighbours.
  expect(chart.querySelector(".alone")?.getAttribute("d")).toBe("M0 75h0M1000 25h0");
  await user.click(screen.getByText("Every day as a table"));
  expect(within(await table("Results by day")).getAllByRole("row")).toHaveLength(3);
});

it("says which days have rows from fewer channels, and marks them", async () => {
  const day = (name: string, channels: number) => ({ ...metrics(name, { clicks: 9 }), channels });
  const days = [day("2027-01-06", 3), day("2027-01-07", 3), day("2027-01-08", 1)];
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, days }];
  const user = open("results");
  expect(await screen.findByText(/^1 of 3 days, the last one, has rows from fewer channels/)).toBeTruthy();
  await user.click(screen.getByText("Every day as a table"));
  const rows = within(await table("Results by day")).getAllByRole("rowheader");
  expect(rows.map((row) => row.textContent.includes("1 of 3 channels"))).toEqual([false, false, true]);
});

it("counts the days with fewer channels, wherever they are", async () => {
  const day = (name: string, channels: number) => ({ ...metrics(name, { clicks: 9 }), channels });
  const days = [day("2027-01-05", 1), day("2027-01-06", 2), day("2027-01-07", 3), day("2027-01-08", 3)];
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, days }];
  open("results");
  expect(await screen.findByText(/^2 of 4 days have rows from fewer channels/)).toBeTruthy();
});

it("says nothing about channels when every day has all of them", async () => {
  answers["GET /campaigns/cmp-1/results"] = [200, FULL];
  open("results");
  await screen.findByRole("img", { name: /^Clicks from/ });
  expect(screen.queryByText(/fewer channels/)).toBeNull();
});

it("says that the spend is over its target although a channel has no number", async () => {
  const spend: Target = {
    metric: "spend",
    target: 900,
    at_most: true,
    measured: null,
    state: "not_met",
    known: 1373.46,
    missing: ["Newsletter"],
  };
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, targets: [spend] }];
  open("results");
  const row = await screen.findByRole("row", { name: /^Spend at most 900.00/ });
  expect(within(row).getByText("Over")).toBeTruthy();
  expect(within(row).getByText("At least 1,373.46")).toBeTruthy();
  expect(within(row).getByText("Spend is missing for Newsletter")).toBeTruthy();
});

it("says that a goal is reached although a channel has no number", async () => {
  const clicks: Target = {
    metric: "clicks",
    target: 100,
    at_most: false,
    measured: null,
    state: "met",
    known: 1818,
    missing: ["Newsletter", "Radio"],
  };
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, targets: [clicks] }];
  open("results");
  const row = await screen.findByRole("row", { name: /^Clicks at least 100/ });
  expect(within(row).getByText("Reached")).toBeTruthy();
  expect(within(row).getByText("At least 1,818")).toBeTruthy();
  expect(within(row).getByText("Clicks are missing for Newsletter and Radio")).toBeTruthy();
});

it("names the channel without a spend when nothing can be said about the target", async () => {
  const spend: Target = {
    metric: "spend",
    target: 900,
    at_most: true,
    measured: null,
    state: "no_data",
    known: 763.62,
    missing: ["Facebook", "Newsletter"],
  };
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, targets: [spend] }];
  open("results");
  const row = await screen.findByRole("row", { name: /^Spend at most 900.00/ });
  expect(within(row).getByText("No data")).toBeTruthy();
  expect(within(row).getByText("Spend is missing for Facebook and Newsletter")).toBeTruthy();
  // A part of the sum could be taken for the whole.
  expect(row.textContent).not.toContain("763.62");
});

it("keeps the sizes of a test closed until they are wanted", async () => {
  const tests: Results["tests"] = [
    { name: "Facebook", rate: "click", hits: 20, base: 1000, sizes: [{ lift: 0.1, per_variant: 80682 }] },
  ];
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, tests }];
  const user = open("results");
  expect(await screen.findByRole("heading", { name: "Size of a test" })).toBeTruthy();
  const summary = screen.getByText("What each variant needs, for 1 measured rate");
  expect(summary.closest("details")?.open).toBe(false);
  expect(within(summary).queryByRole("heading")).toBeNull();
  await user.click(summary);
  expect(summary.closest("details")?.open).toBe(true);
  expect(within(await table("Size for each variant")).getByText("80,682")).toBeTruthy();
});

it("deletes an import after asking", async () => {
  answers["GET /campaigns/cmp-1/results"] = [200, FULL];
  answers["DELETE /campaigns/cmp-1/results/imports/imp-1"] = [200, EMPTY];
  const user = open("results");
  expect(await screen.findByText(/3 rows, 1 replaced by a newer import, 1 left out/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Delete week.csv" }));
  expect(sent.some(({ address }) => address.startsWith("DELETE"))).toBe(false);
  await user.click(screen.getByRole("button", { name: "Delete the import" }));
  expect(await screen.findByText("week.csv was deleted.")).toBeTruthy();
  expect(screen.getByRole("heading", { name: "No results yet" })).toBeTruthy();
});

it("sends a rate as a share and refuses an impossible one", async () => {
  const user = open("results");
  await user.selectOptions(await screen.findByLabelText("Number"), "Click rate");
  const value = screen.getByLabelText("At least (%)");
  await user.type(value, "250");
  await user.click(screen.getByRole("button", { name: "Set the target" }));
  expect(screen.getByText("A number above 0, up to 100")).toBeTruthy();
  await user.clear(value);
  await user.type(value, "2.5");
  const target = { metric: "ctr", target: 0.025, at_most: false, measured: null, state: "no_data", known: null, missing: [] };
  answers["PUT /campaigns/cmp-1/results/targets/ctr"] = [200, { ...EMPTY, targets: [target] }];
  await user.click(screen.getByRole("button", { name: "Set the target" }));
  const row = await screen.findByRole("row", { name: /Click rate at least 2.5%/ });
  expect(within(row).getByText("No data")).toBeTruthy();
  expect(sent.find(({ address }) => address.startsWith("PUT"))?.body).toBe('{"value":0.025}');
  await user.selectOptions(screen.getByLabelText("Number"), "Spend");
  expect(screen.getByLabelText("At most")).toBeTruthy();
});

it("does not name a winner before there is enough data", async () => {
  answers["GET /campaigns/cmp-1/results"] = [200, FULL];
  const side = (index: 0 | 1, share: number) => {
    const shown = FULL.texts[index];
    if (!shown) throw new Error("No such text");
    return { text: shown, hits: shown.metrics.clicks, base: 1000, share };
  };
  const early: TextComparison = {
    rate: "click",
    lift: 0.2,
    first: side(0, 0.02),
    second: side(1, 0.03),
    needed: 21109,
    state: "not_enough",
    p_value: null,
  };
  const query = "GET /campaigns/cmp-1/results/compare?first=ads-1-v1&second=ads-2-v1&rate=click";
  answers[`${query}&lift=0.2`] = [200, early];
  const enough = { ...early, lift: 0.5, needed: 900, state: "second", p_value: 0.0004 };
  answers[`${query}&lift=0.5`] = [200, enough];
  const user = open("results");
  expect(await screen.findByText("Not enough data yet")).toBeTruthy();
  expect(screen.getByText(/each text needs 21,109 impressions/)).toBeTruthy();
  expect(screen.getByText(/20 clicks of 1,000 impressions/)).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Smallest difference that matters"), "50%");
  expect(await screen.findByText("Facebook ad 2, version 1 has the higher click rate")).toBeTruthy();
  expect(screen.queryByText(/different channels/)).toBeNull();
  expect(screen.getByText(/in less than 0.1% of cases/)).toBeTruthy();
  await user.selectOptions(screen.getByLabelText("Second"), "ads-1-v1");
  expect(screen.getByText("Choose two different texts.")).toBeTruthy();
});

it("compares texts of one channel first, and warns about two channels", async () => {
  const email = { ...text(1, 9), tag: "email-1-v1", kind: "email" as const, channel: "Email" };
  answers["GET /campaigns/cmp-1/results"] = [200, { ...FULL, texts: [email, ...FULL.texts] }];
  const user = open("results");
  const first = await screen.findByLabelText<HTMLSelectElement>("First");
  expect(first.value).toBe("ads-1-v1");
  expect(screen.getByLabelText<HTMLSelectElement>("Second").value).toBe("ads-2-v1");
  const side = (shown: TextResult) => ({ text: shown, hits: 9, base: 1000, share: 0.009 });
  answers[
    "GET /campaigns/cmp-1/results/compare?first=email-1-v1&second=ads-2-v1&rate=click&lift=0.2"
  ] = [
    200,
    {
      rate: "click",
      lift: 0.2,
      first: side(email),
      second: side({ ...email, ...FULL.texts[1] }),
      needed: 100,
      state: "no_difference",
      p_value: 0.9,
    },
  ];
  await user.selectOptions(first, "email-1-v1");
  expect(await screen.findByText("No clear difference")).toBeTruthy();
  expect(screen.getByText(/They ran in different channels/)).toBeTruthy();
});

it("makes links and copies them", async () => {
  const user = open("results");
  const landing = await screen.findByLabelText("Landing page");
  await user.type(landing, "https://example.com");
  const url = "https://example.com?utm_source=facebook&utm_content=ads-1-v1";
  const link = {
    tag: "ads-1-v1",
    content_id: "itm-1",
    title: "Ads",
    version: 1,
    number: 1,
    kind: "ad",
    channel: "Facebook",
    format: "",
    label: "Cold",
    url,
  };
  answers["PUT /campaigns/cmp-1/landing-page"] = [
    200,
    { landing_url: "https://example.com", links: [link] },
  ];
  await user.click(screen.getByRole("button", { name: "Make the links" }));
  await user.click(await screen.findByRole("button", { name: "Copy the link of Ad 1, Facebook" }));
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(await navigator.clipboard.readText()).toBe(url);
  vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("not allowed"));
  await user.click(screen.getByRole("button", { name: "Copy the link of Ad 1, Facebook" }));
  expect(await screen.findByText(/Copy it with your keyboard/)).toBeTruthy();
  expect(getSelection()?.toString()).toBe(url);
});

it("shows what is wrong with the address of the landing page", async () => {
  const user = open("results");
  answers["PUT /campaigns/cmp-1/landing-page"] = [422, refusal("invalid_address", "No https.")];
  const landing = await screen.findByLabelText("Landing page");
  await user.type(landing, "example");
  await user.click(screen.getByRole("button", { name: "Make the links" }));
  await waitFor(() => expect(landing.getAttribute("aria-invalid")).toBe("true"));
  expect(screen.getByText("No https.")).toBeTruthy();
});

// ------------------------------------------------------------------ Calendar

const ENTRY = {
  tag: "social-1-v1",
  content_id: "itm-2",
  title: "Social calendar",
  version: 1,
  number: 1,
  kind: "post" as const,
  channel: "Instagram",
  format: "reel",
  label: "First day",
  day: 1,
  date: null,
};
const CALENDAR: Calendar = {
  start: null,
  entries: [
    ENTRY,
    { ...ENTRY, tag: "email-1-v1", kind: "email", channel: "Email", label: "Letter", content_id: "itm-3" },
    { ...ENTRY, tag: "social-2-v1", number: 2, label: "Fourth day", day: 4 },
  ],
};

it("lists the posts and emails by the day of the campaign", async () => {
  answers["GET /campaigns/cmp-1/calendar"] = [200, CALENDAR];
  const user = open("calendar");
  // Seven days a week, also those without a post.
  const week = await screen.findByRole("row", { name: /^1 Day 1 .*Day 7/ });
  const days = within(week).getAllByRole("cell");
  expect(days).toHaveLength(7);
  const dayOf = (link: HTMLElement) => days.findIndex((day) => day.contains(link)) + 1;
  const letter = screen.getByRole("link", { name: /Letter$/ });
  expect(letter.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-3");
  expect(dayOf(letter)).toBe(1);
  expect(dayOf(screen.getByRole("link", { name: /Fourth day$/ }))).toBe(4);
  await user.click(screen.getByRole("button", { name: "List" }));
  expect(screen.getByRole("heading", { name: "Day 1" })).toBeTruthy();
  expect(screen.getByRole("heading", { name: "Day 4" })).toBeTruthy();
  expect(screen.queryByRole("heading", { name: "Day 2" })).toBeNull();
  expect(screen.getByRole("link", { name: /Letter$/ })).toBeTruthy();
  expect(screen.queryByRole("link", { name: /iCalendar/ })).toBeNull();
  expect(screen.getByRole("link", { name: "Enter the dates" }).getAttribute("href")).toBe(
    "/campaigns/cmp-1/launch",
  );
});

it("shows real days once the campaign has a start", async () => {
  const dates: Record<number, string> = { 1: "2026-12-31", 4: "2027-01-03" };
  answers["GET /campaigns/cmp-1/calendar"] = [
    200,
    {
      start: "2026-12-31",
      entries: CALENDAR.entries.map((entry) => ({ ...entry, date: dates[entry.day] })),
    },
  ];
  const user = open("calendar");
  // The first day is a Thursday: its week begins with the Monday before.
  const week = await screen.findByRole("row", { name: /^1 / });
  expect(within(week).getAllByRole("cell")[3]?.querySelector("time")?.dateTime).toBe("2026-12-31");
  await user.click(screen.getByRole("button", { name: "List" }));
  expect(screen.getByRole("heading", { name: /31.*2026 Day 1/ })).toBeTruthy();
  expect(screen.getByRole("heading", { name: /3.*2027 Day 4/ })).toBeTruthy();
  expect(screen.getByRole("link", { name: /iCalendar/ })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Change the dates" })).toBeTruthy();
});

it("says what is missing for a calendar", async () => {
  answers["GET /campaigns/cmp-1/calendar"] = [200, { start: null, entries: [] }];
  open("calendar");
  expect(await screen.findByRole("link", { name: "Open the plan" })).toBeTruthy();
});
