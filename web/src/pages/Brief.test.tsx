import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type {
  BriefOptions,
  Campaign,
  CampaignType,
  NewCampaign,
  Session,
} from "../api/client";
import { createQueryClient, keys } from "../api/queries";
import { routes } from "../app";
import { open, serve } from "../test-campaign";
import { NO_OPTIONS } from "../test-content";

const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};
const TYPE: CampaignType = {
  id: "email-sequence",
  name: "Email sequence",
  description: "Emails",
  deliverables: [{ name: "email", kind: "content.email_sequence@1", title: "Email sequence" }],
  takes_brand: true,
  brief_options: ["objective", "duration_weeks", "key_messages", "exclusions", "language"],
};
const OPTIONS: BriefOptions = {
  objectives: [{ id: "sales", name: "Sales", result: "people place more orders" }],
  currencies: ["CHF", "EUR"],
  languages: [
    { tag: "en", name: "English", word_rules: "on" },
    { tag: "de", name: "German", word_rules: "none" },
    { tag: "it", name: "Italian", word_rules: "off" },
  ],
};
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "email-sequence",
  status: "planned",
  revision: 1,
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
  duration_problem: null,
  skip_steps: [],
  dates: { start: null, end: null },
  brand: null,
  audience: null,
  archived_at: null,
  run: null,
  content: [],
  created_at: "2026-07-01T10:00:00Z",
  updated_at: "2026-07-01T10:00:00Z",
};
const ANSWERS: Record<string, unknown> = {
  "/api/v2/campaigns/cmp-1": CAMPAIGN,
  "/api/v2/session": SESSION,
  "/api/v2/campaign-types": [TYPE],
  "/api/v2/brands": [],
  "/api/v2/brief-options": OPTIONS,
};

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(new Response(JSON.stringify(ANSWERS[url] ?? null), { status: 200 })),
    ),
  );
});

async function openForm(id = "new", client = createQueryClient()) {
  const router = createMemoryRouter(routes, { initialEntries: [`/campaigns/${id}/brief`] });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  await screen.findByLabelText("Product name");
  return userEvent.setup();
}

it("does not call an empty form saved", async () => {
  await openForm();
  expect(screen.queryByText("All changes are saved.")).toBeNull();
  expect(screen.getByRole("status").textContent).toBe(
    "This is saved as a draft while you write.",
  );
});

it("names the missing channels at the choices, not at the field for other ones", async () => {
  const user = await openForm();
  await user.click(screen.getByRole("button", { name: "Review the plan" }));
  const group = screen.getByRole("group", { name: "Channels" });
  const error = document.getElementById(group.getAttribute("aria-describedby") ?? "");
  expect(error?.textContent).toBe("Needed for the plan");
  const other = screen.getByLabelText("Other channels");
  expect(
    (error?.compareDocumentPosition(other) ?? 0) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

/** The bodies that the form sent, oldest first. */
function sent(): NewCampaign[] {
  return vi
    .mocked(fetch)
    .mock.calls.filter(([, init]) => init?.method === "POST")
    .map(([, init]) => JSON.parse(init?.body as string) as NewCampaign);
}

async function openOptions() {
  const user = await openForm();
  await user.click(screen.getByText("Language, budget and more (optional)"));
  await screen.findByRole("option", { name: "German" });
  return user;
}

it("keeps the optional fields closed until someone wants them", async () => {
  await openForm();
  const group = screen.getByText("Language, budget and more (optional)").closest("details");
  expect(group?.open).toBe(false);
});

it("saves the optional fields as values and not as typed text", async () => {
  const user = await openOptions();
  await user.selectOptions(screen.getByLabelText("Language of the texts"), "German");
  await user.selectOptions(screen.getByLabelText("Main objective"), "Sales");
  await user.type(screen.getByLabelText("Budget"), "5,000");
  await user.selectOptions(screen.getByLabelText("Currency"), "CHF");
  await user.type(screen.getByLabelText("Duration in weeks"), "6");
  await user.type(screen.getByLabelText("Key messages"), "Free returns{enter}Made in Turin{enter}");
  await user.type(screen.getByLabelText("Must not be said"), "cheap");
  await vi.waitFor(() => expect(sent()[0]?.brief).toMatchObject({ exclusions: ["cheap"] }), 3000);
  expect(sent()[0]?.brief).toMatchObject({
    language: "de",
    objective: "sales",
    budget: { amount: 5000, currency: "CHF" },
    duration_weeks: 6,
    key_messages: ["Free returns", "Made in Turin"],
  });
});

it("says in which languages no word rule looks for claims", async () => {
  const user = await openOptions();
  const language = screen.getByLabelText("Language of the texts");
  const said = (words: string) => screen.queryByText(new RegExp(words));
  await user.selectOptions(language, "English");
  expect(said("word rules")).toBeNull();
  await user.selectOptions(language, "German");
  expect(said("no word rules for German")).toBeTruthy();
  await user.selectOptions(language, "Italian");
  expect(said("word rules for Italian are switched off")).toBeTruthy();
});

it("does not save a budget that is no whole number, and says why", async () => {
  const user = await openOptions();
  const budget = screen.getByLabelText("Budget");
  await user.type(budget, "about 500");
  expect(budget.getAttribute("aria-invalid")).toBe("true");
  expect(screen.getByText("Write a whole number, such as 12 or 5000")).toBeTruthy();
  expect(screen.getByText("Not saved. A field needs a change first. It is marked.")).toBeTruthy();
  expect(sent()).toEqual([]);
});

it("says which fields this type of campaign does not use", async () => {
  await openOptions();
  const described = (label: string) =>
    document.getElementById(
      screen.getByLabelText(label).getAttribute("aria-describedby")?.split(" ")[0] ?? "",
    )?.textContent;
  expect(described("Budget")).toBe("This type of campaign does not use it.");
  expect(described("Duration in weeks")).toMatch(/end within it/);
});

it("says at the duration that the campaign dates are longer, and not about a new number", async () => {
  const duration_problem = "The campaign dates cover 6 weeks, but the duration is 4 weeks.";
  const brief = { ...CAMPAIGN.brief, duration_weeks: 4 };
  const saved = { ...CAMPAIGN, workflow: TYPE.id, brief, duration_problem };
  serve({
    "GET /campaigns/cmp-1": [200, saved],
    "GET /campaign-types": [200, [TYPE]],
    "GET /brief-options": [200, OPTIONS],
    "PATCH /campaigns/cmp-1": [
      200,
      { ...saved, revision: 5, brief: { ...brief, duration_weeks: 6 }, duration_problem: null },
    ],
  });
  const user = open("brief");
  const weeks = await screen.findByLabelText("Duration in weeks");
  expect(screen.getByText(duration_problem)).toBeTruthy();
  await user.clear(weeks);
  await user.type(weeks, "6");
  expect(screen.queryByText(duration_problem)).toBeNull();
  await screen.findByText("All changes are saved.", undefined, { timeout: 3000 });
  expect(screen.queryByText(duration_problem)).toBeNull();
});

it("shows a change that the assistant made, but not over words that are not saved", async () => {
  const client = createQueryClient();
  const user = await openForm("cmp-1", client);
  const change = (revision: number, tone: string) =>
    act(() => {
      client.setQueryData(keys.campaign("cmp-1"), {
        ...CAMPAIGN,
        revision,
        brief: { ...CAMPAIGN.brief, tone },
      });
    });
  change(2, "Calm");
  expect(await screen.findByDisplayValue("Calm")).toBe(screen.getByLabelText("Tone"));

  await user.type(screen.getByLabelText("Goal"), " and visits");
  change(3, "Loud");
  expect(screen.getByLabelText("Tone")).toHaveProperty("value", "Calm");
  expect(screen.getByLabelText("Goal")).toHaveProperty("value", "Orders and visits");
});
