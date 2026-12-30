import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Campaign, OptionsOffer, Refinable, Run } from "../../api/client";
import { createQueryClient } from "../../api/queries";
import { placeLabel } from "../../lib/forms";
import { NO_OPTIONS } from "../../test-content";
import { Refine } from "./Refine";

const NOW = "2026-07-01T10:00:00Z";
const DATA = { name: "Launch", emails: [{ subject: "Hello" }, { subject: "Second" }] };
const ITEM = {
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
  updated_at: NOW,
} satisfies Campaign["content"][number];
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
  content: [ITEM],
  created_at: NOW,
  updated_at: NOW,
};
const ABOUT: Refinable = {
  refused: null,
  whole_refused: null,
  parts: ["name", "emails.0", "emails.0.subject", "emails.1", "emails.1.subject"],
  expected_calls: 1,
  max_calls: 4,
  outcome: null,
  offers: [],
};
const OFFER: OptionsOffer = {
  id: "opt-1",
  origin: "variation",
  version: 2,
  part: "emails.1.subject",
  instruction: "",
  options: ["<b>One</b>", "Two"],
  language: "it",
  asked: 3,
  dropped: { same: 1, limit: 0, banned: 2 },
  now: "Second",
  changed: false,
  changes: null,
  simulated: false,
  created_at: NOW,
};
const AT = "/campaigns/cmp-1/content/itm-1";

let answers: Record<string, [status: number, body: unknown]>;
let sent: Record<string, unknown>;

beforeEach(() => {
  sent = {};
  answers = {
    "GET /session": [200, { user: "api_key", permissions: ["read", "edit"], expires_at: null, provider: "groq", simulated: false, version: "0" }],
    [`GET ${AT}/refine`]: [200, ABOUT],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const request = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      if (typeof options.body === "string") sent[request] = JSON.parse(options.body);
      const [status, body] = answers[request] ?? [
        404,
        { error: { type: "not_found", message: `No answer for ${request}`, details: [] } },
      ];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

function show(props: { campaign?: Campaign; blocked?: boolean } = {}) {
  const tell = vi.fn();
  const store = vi.fn();
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>
        <Refine
          tools={document.body}
          campaign={props.campaign ?? CAMPAIGN}
          item={ITEM}
          data={DATA}
          blocked={props.blocked ?? false}
          store={store}
          tell={tell}
          lang="en"
          label={(place) => placeLabel(ITEM.kind, place)}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { user: userEvent.setup(), tell, store };
}

const findButton = (name: string) => screen.findByRole("button", { name });
const run = (change: Partial<Run>): Campaign => ({
  ...CAMPAIGN,
  run: {
    id: "run-1",
    status: "completed",
    running: false,
    can_resume: false,
    can_cancel: false,
    change: { content_id: "itm-1", part: "emails.1", instruction: "Shorter", options: null },
    ...change,
  } as Run,
});

it("asks for a change of one field and says what it costs", async () => {
  const { user } = show();
  await user.click(screen.getByRole("button", { name: "Ask for a change" }));
  const part = await screen.findByLabelText("Part");
  expect(document.activeElement).toBe(part);
  screen.getByText(/^1 model call\. The model writes the whole text again/);
  expect(screen.queryByRole("button", { name: "Show 3 options" })).toBeNull();

  await user.selectOptions(part, "Email 2: Second");
  await user.selectOptions(screen.getByLabelText("Field"), "Subject line");
  screen.getByText(/The rest stays word for word\./);
  await user.type(screen.getByLabelText("What should be different?"), " Shorter ");
  answers[`POST ${AT}/refine`] = [202, run({ status: "running", running: true })];
  await user.click(screen.getByRole("button", { name: "Write a new version" }));
  expect(sent[`POST ${AT}/refine`]).toEqual({
    base_version: 2,
    part: "emails.1.subject",
    instruction: "Shorter",
  });
  await screen.findByRole("button", { name: "Ask for a change" });
});

it("needs words for a change, but not for options", async () => {
  const { user } = show();
  await user.click(screen.getByRole("button", { name: "Ask for a change" }));
  await user.selectOptions(await screen.findByLabelText("Part"), "Name of the sequence: Launch");
  await user.click(screen.getByRole("button", { name: "Write a new version" }));
  screen.getByText("Write what should be different.");
  expect(sent).toEqual({});

  answers[`POST ${AT}/options`] = [
    429,
    { error: { type: "rate_limited", message: "Wait a minute, then try again.", details: [] } },
  ];
  await user.click(screen.getByRole("button", { name: "Show 3 options" }));
  expect(sent[`POST ${AT}/options`]).toEqual({
    base_version: 2,
    part: "name",
    instruction: "",
    count: 3,
  });
  expect((await screen.findByRole("alert")).textContent).toContain("Wait a minute, then try again.");
});

it("shows the options as text, says why there are too few, and takes one", async () => {
  answers[`GET ${AT}/refine`] = [200, { ...ABOUT, offers: [OFFER] }];
  answers[`POST ${AT}/options/opt-1/pick`] = [201, { version: { number: 3 } }];
  const { user, tell, store } = show();
  const offer = await screen.findByRole("region", { name: "Options for email 2, subject line" });
  // The brief asks for Italian by now, and the text is still in English.
  expect(within(offer).getByText("<b>One</b>").lang).toBe("it");
  expect(within(offer).getByText("Second").lang).toBe("en");
  within(offer).getByText(
    "You asked for 3 options and got 2. The model wrote 3 more, which were left out: 1 was already " +
      "in the text or the same as another option and 2 used words that the brand or the brief rules out.",
  );
  await user.click(within(offer).getByRole("button", { name: "Use option 2" }));
  expect(sent[`POST ${AT}/options/opt-1/pick`]).toEqual({ base_version: 2, option: 1 });
  expect(store).toHaveBeenCalled();
  expect(tell).toHaveBeenCalledWith("Saved as version 3.");
});

it("says nothing of what was left out when there are as many options as asked for", async () => {
  const none = { same: 0, limit: 0, banned: 0 };
  const offers = [
    { ...OFFER, asked: 2 },
    { ...OFFER, id: "opt-2", part: "emails.0.subject", dropped: none },
  ];
  answers[`GET ${AT}/refine`] = [200, { ...ABOUT, offers }];
  show();
  const enough = await screen.findByRole("region", { name: "Options for email 2, subject line" });
  expect(enough.textContent).not.toContain("left out");
  expect(enough.textContent).not.toContain("You asked for");
  const few = screen.getByRole("region", { name: "Options for email 1, subject line" });
  within(few).getByText("You asked for 3 options and got 2. The model wrote no more.");
});

it("lets the user decide about a change that came after an edit", async () => {
  const late = {
    ...OFFER,
    origin: "refined",
    version: 1,
    part: "emails.1",
    instruction: "Shorter",
    options: [{ subject: "2nd" }],
    asked: 1,
    dropped: { same: 0, limit: 0, banned: 0 },
    changes: [{ path: "emails.1.subject", change: "changed", segments: [{ op: "added", text: "2nd" }] }],
  };
  answers[`GET ${AT}/refine`] = [200, { ...ABOUT, outcome: "waiting", offers: [late] }];
  answers[`POST ${AT}/options/opt-1/pick`] = [201, { version: { number: 3 } }];
  const { user } = show({ campaign: run({}) });
  const offer = await screen.findByRole("region", { name: "Not added yet: your change to email 2" });
  expect(offer.textContent).toContain("The edit was somewhere else, so adding the change keeps it.");
  within(offer).getByText("2nd");
  await user.click(within(offer).getByRole("button", { name: "Add it as version 3" }));
  expect(sent[`POST ${AT}/options/opt-1/pick`]).toEqual({ base_version: 2, option: 0 });
});

it("changes nothing while the text has changes that are not saved", async () => {
  answers[`GET ${AT}/refine`] = [200, { ...ABOUT, offers: [OFFER] }];
  const { user } = show({ blocked: true });
  expect(await findButton("Use option 1")).toHaveProperty("disabled", true);
  await user.click(screen.getByRole("button", { name: "Ask for a change" }));
  expect(await findButton("Write a new version")).toHaveProperty("disabled", true);
  expect(screen.getAllByText("Save or drop your changes to the text first.")).toHaveLength(2);
});

it("says so when the answer was the same as the text", async () => {
  answers[`GET ${AT}/refine`] = [200, { ...ABOUT, outcome: "unchanged" }];
  show({ campaign: run({}) });
  await screen.findByText("Your last request changed nothing");
});

it("shows a run that goes on, and lets the user cancel it", async () => {
  const { user } = show({ campaign: run({ status: "running", running: true, can_cancel: true }) });
  screen.getByText("Working on Email 2");
  expect(screen.queryByRole("button", { name: "Ask for a change" })).toBeNull();
  answers["POST /campaigns/cmp-1/cancel"] = [200, run({ status: "cancelled" })];
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("closes with the focus back on the button", async () => {
  const { user } = show();
  await user.click(screen.getByRole("button", { name: "Ask for a change" }));
  await user.click(screen.getByRole("button", { name: "Close" }));
  const opener = await findButton("Ask for a change");
  await vi.waitFor(() => {
    expect(document.activeElement).toBe(opener);
  });
});
