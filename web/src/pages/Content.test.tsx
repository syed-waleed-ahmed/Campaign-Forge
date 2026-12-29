import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Campaign, Content, Session, Version } from "../api/client";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";

const NOW = "2026-07-01T10:00:00Z";
const EMAIL = {
  purpose: "Introduce",
  subject: "Hello",
  preview_text: "",
  body: "Text",
  call_to_action: "Read more",
};
const VERSION: Version = {
  number: 1,
  origin: "generated",
  restored_from: null,
  note: "",
  simulated: false,
  model: "some-model",
  created_at: NOW,
};
const CONTENT: Content = {
  id: "itm-1",
  name: "email",
  title: "Email sequence",
  kind: "content.email_sequence@1",
  newest_version: 1,
  outdated: false,
  version: VERSION,
  data: { name: "Launch", emails: [0, 3, 7].map((send_day) => ({ ...EMAIL, send_day })) },
  html: "<p>Text</p>",
  limits: { subject: { max: 150, recommended: 60 } },
  notes: [],
  language: null,
  word_rules: { language: "en", name: "English", state: "on", message: "" },
  key_messages: [],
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
    objective: null,
    budget: null,
    duration_weeks: null,
    key_messages: [],
    exclusions: [],
    language: null,
  },
  missing: [],
  skip_steps: [],
  run: null,
  content: [
    {
      id: "itm-1",
      name: "email",
      title: "Email sequence",
      kind: CONTENT.kind,
      version: 1,
      origin: "generated",
      outdated: false,
      simulated: false,
      updated_at: NOW,
    },
  ],
  created_at: NOW,
  updated_at: NOW,
};
const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
const refusal = (type: string, message: string, details: string[] = []) => ({
  error: { type, message, details },
});

beforeEach(() => {
  answers = {
    "GET /session": [200, SESSION],
    "GET /campaigns/cmp-1": [200, CAMPAIGN],
    "GET /campaigns/cmp-1/content/itm-1?version=1": [200, CONTENT],
    "GET /campaigns/cmp-1/content/itm-1/versions": [200, [VERSION]],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const answer = answers[`${options.method ?? "GET"} ${url.replace("/api/v2", "")}`];
      const [status, body] = answer ?? [404, refusal("not_found", `No answer for ${url}`)];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

async function openEditor() {
  const router = createMemoryRouter(routes, {
    initialEntries: ["/campaigns/cmp-1/content/itm-1"],
  });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  const first = await screen.findByRole("region", { name: "Email 1" });
  const subject = within(first).getByLabelText<HTMLInputElement>("Subject line");
  const user = userEvent.setup();
  await user.clear(subject);
  await user.type(subject, "Changed");
  return { user, subject };
}
const SAVE = "POST /campaigns/cmp-1/content/itm-1/versions";

it("shows a refusal of the server at its field and keeps the text", async () => {
  const { user, subject } = await openEditor();
  answers[SAVE] = [
    422,
    refusal("invalid_edit", "The text does not fit its contract.", [
      "emails.0.subject: Not this word",
    ]),
  ];
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByText("Not this word");
  expect(subject.value).toBe("Changed");
  expect(subject.getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(subject);
  // The message is about the text as it was.
  await user.type(subject, "!");
  expect(screen.queryByText("Not this word")).toBeNull();
});

it("lists what to check with its field and its words", async () => {
  const note = { source: "claim", path: "emails.1.body", quote: "biodegradable", message: "Why" };
  answers["GET /campaigns/cmp-1/content/itm-1?version=1"] = [200, { ...CONTENT, notes: [note] }];
  await openEditor();
  const notes = screen.getByRole("region", { name: "To check (1)" });
  expect(within(notes).getByText("Email 2, body")).toBeTruthy();
  expect(within(notes).getByText("biodegradable")).toBeTruthy();
});

it("keeps the text when the session has ended", async () => {
  const { user, subject } = await openEditor();
  const signedOut: Answer = [401, refusal("unauthorized", "Sign in.")];
  answers["GET /session"] = answers[SAVE] = signedOut;
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByText("Your session has ended");
  expect(subject.value).toBe("Changed");

  answers["GET /session"] = [200, SESSION];
  const second = { ...VERSION, number: 2, origin: "edited" };
  answers[SAVE] = [201, { ...CONTENT, newest_version: 2, version: second }];
  answers["GET /campaigns/cmp-1"] = [
    200,
    { ...CAMPAIGN, content: CAMPAIGN.content.map((item) => ({ ...item, version: 2 })) },
  ];
  answers["GET /campaigns/cmp-1/content/itm-1/versions"] = [200, [second, VERSION]];
  await user.click(screen.getByRole("button", { name: "I have signed in" }));
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByRole("link", { name: "Version 2" });
  expect(screen.queryByText("Your session has ended")).toBeNull();
  expect(screen.queryByRole("region", { name: "Unsaved changes" })).toBeNull();
});

it("has nothing to save when a change is undone", async () => {
  const { user, subject } = await openEditor();
  expect(screen.getByRole("region", { name: "Unsaved changes" })).toBeTruthy();
  await user.clear(subject);
  await user.type(subject, "Hello");
  expect(screen.queryByRole("region", { name: "Unsaved changes" })).toBeNull();
});

it("says what was not checked, and where the key messages stand", async () => {
  const message = "There are no word rules for German.";
  answers["GET /campaigns/cmp-1/content/itm-1?version=1"] = [
    200,
    {
      ...CONTENT,
      language: "de",
      word_rules: { language: "de", name: "German", state: "none", message },
      key_messages: [
        { text: "Free returns", places: ["emails.0.body", "emails.2.body"] },
        { text: "Made in Turin", places: [] },
      ],
    },
  ];
  await openEditor();
  const unchecked = screen.getByRole("region", { name: "Claims not checked" });
  expect(within(unchecked).getByText(message)).toBeTruthy();
  const messages = within(screen.getByRole("region", { name: "Key messages" }));
  expect(messages.getByText("Word for word in: Email 1, body and Email 3, body.")).toBeTruthy();
  expect(messages.getByText(/^Not found word for word\./)).toBeTruthy();
  expect(screen.getAllByLabelText("Body")[0]?.lang).toBe("de");
});
