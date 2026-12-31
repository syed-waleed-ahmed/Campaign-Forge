import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Assistant, Campaign, Proposal, Turn } from "../../api/client";
import { createQueryClient } from "../../api/queries";
import { CampaignFrame } from "../../pages/Campaign";
import { NO_OPTIONS } from "../../test-content";

const NOW = "2026-07-01T10:00:00Z";
const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "email-sequence",
  status: "planned",
  revision: 4,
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
  content: [
    {
      id: "itm-1",
      name: "email",
      title: "Email sequence",
      kind: "content.email_sequence@1",
      version: 2,
      origin: "generated",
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
};
const TURN: Turn = {
  id: "trn-1",
  question: "What is the tone?",
  asked_by: null,
  about: null,
  state: "answered",
  answer: "The tone is plain.",
  error: null,
  retry_after: null,
  refused: [],
  unknown_numbers: [],
  proposals: [],
  model: "groq/openai/gpt-oss-120b",
  simulated: false,
  created_at: NOW,
};
const BRIEF: Proposal = {
  id: "prp-1",
  state: "open",
  outdated: null,
  change: {
    kind: "change_brief",
    changes: [
      { field: "tone", old: "Plain", new: "Calm", old_text: "Plain", new_text: "Calm" },
      {
        field: "channels",
        old: ["email"],
        new: ["email", "linkedin"],
        old_text: "email",
        new_text: "email, linkedin",
      },
    ],
  },
  expected_calls: 0,
};
const talk = (...turns: Partial<Turn>[]): Assistant => ({
  turns: turns.map((turn, index) => ({ ...TURN, id: `trn-${index}`, ...turn })),
  older: 0,
  expected_calls: 1,
});
const failure = (status: number, message: string): [number, unknown] => [
  status,
  { error: { type: "x", message, details: [] } },
];
const AT = "/campaigns/cmp-1/assistant";

let answers: Record<string, [status: number, body: unknown]>;
let sent: Record<string, unknown>;

beforeEach(() => {
  sent = {};
  answers = {
    "GET /campaigns/cmp-1": [200, CAMPAIGN],
    [`GET ${AT}`]: [200, talk()],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const request = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      sent[request] = typeof options.body === "string" ? JSON.parse(options.body) : null;
      const [status, body] = answers[request] ?? failure(404, `No answer for ${request}`);
      return Promise.resolve(
        new Response(status === 204 ? null : JSON.stringify(body), { status }),
      );
    }),
  );
});

async function open(at = "/campaigns/cmp-1/plan") {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/campaigns/:id" element={<CampaignFrame />}>
            <Route path="plan" element={<p>The page</p>} />
            <Route path="content/:itemId" element={<p>The page</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Assistant" }));
  return screen.findByRole("region", { name: "Assistant" });
}
const message = () => screen.getByLabelText("Your message");

it("is closed until it is opened, and gives the focus back", async () => {
  const panel = await open();
  const opener = screen.getByRole("button", { name: "Assistant" });
  expect(opener.getAttribute("aria-expanded")).toBe("true");
  expect(document.activeElement).toBe(message());
  await within(panel).findByText(/You see every change before it is made/);
  expect(screen.getByText("The page")).toBeTruthy();

  await userEvent.keyboard("Half a question{Escape}");
  expect(screen.queryByRole("region", { name: "Assistant" })).toBeNull();
  expect(opener.getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(opener);
  await userEvent.keyboard("{Enter}");
  expect(message()).toHaveProperty("value", "Half a question");
});

it("asks about the text that is open, and says that it works", async () => {
  await open("/campaigns/cmp-1/content/itm-1");
  answers[`POST ${AT}/messages`] = [202, talk({ state: "working", answer: "" })];
  answers[`POST ${AT}/stop`] = [200, talk({ state: "stopped", answer: "" })];
  expect(screen.getByRole("button", { name: "Send" })).toHaveProperty("disabled", true);
  await userEvent.type(message(), "What is the tone?{Control>}{Enter}{/Control}");

  await screen.findByText("Working...");
  expect(sent[`POST ${AT}/messages`]).toEqual({ question: "What is the tone?", about: "itm-1" });
  expect(message()).toHaveProperty("value", "");
  await userEvent.type(message(), "Next");
  expect(screen.getByRole("button", { name: "Send" })).toHaveProperty("disabled", true);

  await userEvent.click(screen.getByRole("button", { name: "Stop" }));
  await screen.findByText(/It was stopped/);
  screen.getByRole("button", { name: "Ask again" });
  expect(message()).toHaveProperty("value", "Next");
});

it("asks about no text on the page of the brand check", async () => {
  await open("/campaigns/cmp-1/content/brand-check");
  answers[`POST ${AT}/messages`] = [202, talk()];
  await userEvent.type(message(), "What is the tone?{Control>}{Enter}{/Control}");
  await waitFor(() =>
    expect(sent[`POST ${AT}/messages`]).toEqual({ question: "What is the tone?", about: null }),
  );
});

it("keeps the message when it could not be sent", async () => {
  await open();
  answers[`POST ${AT}/messages`] = failure(503, "Too many answers are being written. Try again.");
  await userEvent.type(message(), "What is the tone?");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText(/Too many answers/);
  expect(message()).toHaveProperty("value", "What is the tone?");

  answers[`POST ${AT}/messages`] = [202, talk({ state: "working", answer: "" })];
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Working...");
  expect(screen.queryByText(/Too many answers/)).toBeNull();
});

it("shows an answer as text, with what to doubt", async () => {
  answers[`GET ${AT}`] = [
    200,
    talk({
      answer: "<img src=x onerror=alert(1)> [here](javascript:alert(1)) 40 percent",
      unknown_numbers: ["40"],
      refused: ["A change of a field that does not exist: price"],
      simulated: true,
    }),
  ];
  const panel = await open();
  await within(panel).findByText(/<img src=x onerror=alert\(1\)> \[here\]\(javascript:/);
  expect(panel.querySelector("img, a, script")).toBeNull();
  within(panel).getByText("Simulated");
  within(panel).getByText(/Not in the data of this campaign: 40\./);
  within(panel).getByText("A change of a field that does not exist: price");
});

it("says how long a rate limit lasts, and asks again", async () => {
  answers[`GET ${AT}`] = [
    200,
    talk({ state: "failed", answer: "", error: "The limit is used up.", retry_after: 240 }),
  ];
  answers[`POST ${AT}/retry`] = [202, talk({ state: "working", answer: "" })];
  await open();
  await screen.findByText(/The limit is used up\. The provider asks to wait 4 minutes\./);
  await userEvent.click(screen.getByRole("button", { name: "Ask again" }));
  await screen.findByText("Working...");
});

it("applies a change of the brief only when the user says so", async () => {
  answers[`GET ${AT}`] = [200, talk({ proposals: [BRIEF] })];
  await open();
  const card = await screen.findByRole("region", { name: "Change the brief" });
  within(card).getByText("Tone");
  expect([...card.querySelectorAll("del")].map((old) => old.textContent)).toEqual([
    "Plain",
    "email",
  ]);
  expect([...card.querySelectorAll("ins")].map((next) => next.textContent)).toEqual([
    "Calm",
    "email, linkedin",
  ]);
  const applying = `POST ${AT}/proposals/prp-1/apply`;
  expect(sent).not.toHaveProperty([applying]);

  answers[applying] = [200, { ...CAMPAIGN, revision: 5 }];
  answers[`GET ${AT}`] = [200, talk({ proposals: [{ ...BRIEF, state: "applied" }] })];
  await userEvent.click(within(card).getByRole("button", { name: "Apply" }));
  await within(card).findByText(/Applied\./);
  expect(sent[applying]).toEqual({ revision: 4 });
  expect(within(card).queryByRole("button")).toBeNull();
  expect(document.activeElement).toBe(card);
});

it("shows the optional fields of the brief in words", async () => {
  const changes: Proposal = {
    ...BRIEF,
    change: {
      kind: "change_brief",
      changes: [
        { field: "language", old: null, new: "it", old_text: "", new_text: "Italian" },
        {
          field: "budget",
          old: { amount: 5000, currency: "EUR" },
          new: null,
          old_text: "EUR 5,000",
          new_text: "",
        },
      ],
    },
  };
  answers[`GET ${AT}`] = [200, talk({ proposals: [changes] })];
  await open();
  const card = await screen.findByRole("region", { name: "Change the brief" });
  within(card).getByText("Language of the texts");
  expect(within(card).getByText("Italian").tagName).toBe("INS");
  expect(within(card).getByText("EUR 5,000").tagName).toBe("DEL");
  expect(within(card).getAllByText("(empty)")).toHaveLength(2);
});

it("shows a new value of a fact, and that the texts keep the old one", async () => {
  const fact: Proposal = {
    ...BRIEF,
    change: {
      kind: "change_fact",
      fact_id: "fct-1",
      revision: 2,
      label: "Price",
      old: "29 EUR",
      new: "35 EUR",
      source: "Price list",
    },
  };
  answers[`GET ${AT}`] = [200, talk({ proposals: [fact] })];
  await open();
  const card = await screen.findByRole("region", { name: "Change the fact sheet" });
  within(card).getByText("Price");
  expect(card.querySelector("del")?.textContent).toBe("29 EUR");
  expect(card.querySelector("ins")?.textContent).toBe("35 EUR");
  within(card).getByText("The source stays: Price list");
  within(card).getByText(/The texts keep the old value/);

  answers[`POST ${AT}/proposals/prp-1/apply`] = [200, CAMPAIGN];
  answers[`GET ${AT}`] = [200, talk({ proposals: [{ ...fact, state: "applied" }] })];
  await userEvent.click(within(card).getByRole("button", { name: "Apply" }));
  const link = await within(card).findByRole("link", { name: "See the facts" });
  expect(link.getAttribute("href")).toBe("/campaigns/cmp-1/facts");
});

it("shows why a change was refused", async () => {
  answers[`GET ${AT}`] = [200, talk({ proposals: [BRIEF] })];
  answers[`POST ${AT}/proposals/prp-1/apply`] = failure(409, "The brief was changed.");
  await open();
  const card = await screen.findByRole("region", { name: "Change the brief" });
  answers[`GET ${AT}`] = [
    200,
    talk({ proposals: [{ ...BRIEF, outdated: "The tone was changed in the meantime." }] }),
  ];
  await userEvent.click(within(card).getByRole("button", { name: "Apply" }));
  await within(card).findByText("The brief was changed.");
  await within(card).findByText(/The tone was changed in the meantime/);
  expect(within(card).queryByRole("button", { name: "Apply" })).toBeNull();
  within(card).getByRole("button", { name: "Dismiss" });
});

it("shows what a change of a text and new texts would do", async () => {
  answers[`GET ${AT}`] = [
    200,
    talk({
      proposals: [
        {
          ...BRIEF,
          id: "prp-2",
          expected_calls: 1,
          change: {
            kind: "refine_text",
            content_id: "itm-1",
            title: "Email sequence",
            version: 2,
            part: "emails.1",
            instruction: "Shorter",
          },
        },
        {
          ...BRIEF,
          id: "prp-3",
          state: "dismissed",
          expected_calls: 2,
          change: {
            kind: "generate_text",
            name: "email",
            writes: ["Strategy", "Email sequence"],
            expected_calls: 2,
          },
        },
      ],
    }),
  ];
  await open();
  const refine = await screen.findByRole("region", { name: /^Change Email sequence: Email/ });
  within(refine).getByText("Shorter");
  within(refine).getByText("1 model call");
  const write = screen.getByRole("region", { name: "Write from the brief" });
  within(write).getByText(/Strategy and Email sequence/);
  within(write).getByText("Dismissed");
  expect(within(write).queryByRole("button")).toBeNull();
});

it("deletes the conversation after a question", async () => {
  answers[`GET ${AT}`] = [200, talk({})];
  answers[`DELETE ${AT}`] = [204, null];
  const panel = await open();
  await within(panel).findByText("The tone is plain.");
  await userEvent.click(within(panel).getByRole("button", { name: "Delete messages" }));
  expect(sent).not.toHaveProperty([`DELETE ${AT}`]);
  await userEvent.click(screen.getByRole("button", { name: "Delete it" }));
  await within(panel).findByText(/You see every change before it is made/);
  expect(within(panel).queryByText("The tone is plain.")).toBeNull();
});
