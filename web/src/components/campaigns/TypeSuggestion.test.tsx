import { act, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CampaignType } from "../../api/client";
import type { Sources } from "../../api/sources";
import type { TypeSuggestion } from "../../api/type-advice";
import { CAMPAIGN, type Server, open, refusal, serve } from "../../test-campaign";
import { SESSION } from "../../test-content";

/** The suggested type of a campaign, on the page of its brief. */

const type = (id: string, name: string): CampaignType => ({
  id,
  name,
  description: name,
  deliverables: [{ name: "copy", kind: "content.copy@1", title: "Core copy" }],
  takes_brand: false,
  brief_options: [],
});
const TYPES = [type("email-sequence", "Email sequence"), type("full-campaign", "Full campaign")];
const SAVED = { ...CAMPAIGN, workflow: "email-sequence", skip_steps: [] as string[] };
const FOUND: TypeSuggestion = {
  id: "run-1",
  running: false,
  workflow: "full-campaign",
  leave_out: [{ id: "social", name: "Social media" }],
  reason: "The goal needs ads and emails.",
  problem: null,
  retry_after: null,
  simulated: false,
};
const ASK = "POST /campaign-types/suggestions";
/** The page of the brief also shows the sources. Without an answer that part has a
 *  problem of its own, with a second "Try again". */
const NO_SOURCES: Sources = {
  campaign_revision: 4,
  sources: [],
  max_sources: 10,
  read_by: [],
  read_limit: 6000,
  read_url_limit: 200,
};
const NOTHING = { ...FOUND, workflow: null, leave_out: [], reason: "" };

function start(answers: Server["answers"] = {}, saved = SAVED) {
  const server = serve({
    "GET /campaigns/cmp-1": [200, saved],
    "GET /campaign-types": [200, TYPES],
    "GET /brief-options": [200, { objectives: [], currencies: [], languages: [] }],
    "GET /campaigns/cmp-1/sources": [200, NO_SOURCES],
    "PATCH /campaigns/cmp-1": [200, { ...saved, revision: 5 }],
    [ASK]: [202, FOUND],
    ...answers,
  });
  return { server, user: open("brief") };
}
/** The first page of a file takes its time. */
const button = () =>
  screen.findByRole("button", { name: "Suggest a type" }, { timeout: 5000 });
const chosen = () => screen.getByLabelText<HTMLSelectElement>("Type").value;
const asked = ({ sent }: Server) => sent.filter(([name]) => name === ASK);
const patches = ({ sent }: Server) =>
  sent.filter(([name]) => name.startsWith("PATCH")).map(([, body]) => body);

afterEach(() => {
  vi.useRealTimers();
});

it("suggests a type with its reason, and changes it only when a person says so", async () => {
  const { server, user } = start();
  await user.click(await button());
  await screen.findByText("Suggested: Full campaign");
  expect(asked(server)).toEqual([[ASK, { brief: SAVED.brief }]]);
  expect(screen.getByText("The goal needs ads and emails.")).toBeTruthy();
  expect(screen.getByText(/Without these steps: Social media\./)).toBeTruthy();
  expect(chosen()).toBe("email-sequence");
  expect(patches(server)).toEqual([]);

  await user.click(screen.getByRole("button", { name: "Use this" }));
  expect(chosen()).toBe("full-campaign");
  expect(document.activeElement).toBe(screen.getByLabelText("Type"));
  expect(screen.queryByRole("button", { name: "Use this" })).toBeNull();
  expect(screen.getByText("This is the type that you have chosen.")).toBeTruthy();
  await vi.waitFor(() => expect(patches(server)).toHaveLength(1), 3000);
  expect(patches(server)[0]).toMatchObject({ workflow: "full-campaign", skip_steps: ["social"] });
});

it("offers no suggestion once the role only reads, although the brief stays a form", async () => {
  const reads = { ...SESSION, permissions: ["read"] };
  const message = "A viewer can read everything, but not change it.";
  const { user } = start({
    "GET /session": [
      [200, SESSION],
      [200, reads],
    ],
    [ASK]: [403, refusal("forbidden", message)],
  });
  await user.click(await button());
  await vi.waitFor(() =>
    expect(screen.queryByRole("button", { name: "Suggest a type" })).toBeNull(),
  );
  expect(screen.getByLabelText("Goal")).toBeTruthy();
});

it("starts another type with every step", async () => {
  const { server, user } = start();
  await user.click(await button());
  await user.click(await screen.findByRole("button", { name: "Use this" }));
  await user.selectOptions(screen.getByLabelText("Type"), "Email sequence");
  await vi.waitFor(() => expect(patches(server)).toHaveLength(1), 3000);
  expect(patches(server)[0]).toMatchObject({ workflow: "email-sequence" });
  expect(patches(server)[0]).not.toHaveProperty("skip_steps");
});

it("keeps what was left out by hand when the type stays the same", async () => {
  const { server, user } = start(
    {},
    { ...SAVED, workflow: "full-campaign", skip_steps: ["visuals"] },
  );
  await user.click(await button());
  await user.click(await screen.findByRole("button", { name: "Use this" }));
  await vi.waitFor(() => expect(patches(server)).toHaveLength(1), 3000);
  expect(patches(server)[0]).toMatchObject({ skip_steps: ["visuals", "social"] });
});

it("waits for a complete brief", async () => {
  const { server, user } = start();
  await button();
  await user.clear(screen.getByLabelText("Goal"));
  expect(await button()).toHaveProperty("disabled", true);
  expect(screen.getByText("A model can suggest one when the brief is complete.")).toBeTruthy();
  await user.type(screen.getByLabelText("Goal"), "Visits");
  expect(await button()).toHaveProperty("disabled", false);
  // What it can cost is said before the click.
  expect(
    screen.getByText(/usually one call, and a second one if its first answer cannot be read/),
  ).toBeTruthy();
  expect(asked(server)).toEqual([]);
});

it("does not show a suggestion for an earlier brief as current", async () => {
  const { user } = start();
  await user.click(await button());
  await screen.findByText("Suggested: Full campaign");
  await user.type(screen.getByLabelText("Goal"), "!");
  expect(screen.queryByText("Suggested: Full campaign")).toBeNull();
  expect(
    screen.getByText(
      "The brief has changed since the last suggestion. A new one is usually one call.",
    ),
  ).toBeTruthy();
  await user.type(screen.getByLabelText("Goal"), "{Backspace}");
  expect(screen.getByText("Suggested: Full campaign")).toBeTruthy();
});

it("waits for the answer, and asks for it until it is there", async () => {
  const { user } = start({
    [ASK]: [202, { ...NOTHING, running: true }],
    "GET /campaign-types/suggestions/run-1": [
      [200, { ...NOTHING, running: true }],
      [200, FOUND],
    ],
  });
  const ask = await button();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  await user.click(ask);
  const waiting = await screen.findByRole("button", { name: "Reading the brief..." });
  expect(waiting).toHaveProperty("disabled", true);
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(await screen.findByText("Suggested: Full campaign")).toBeTruthy();
});

it("says why there is no suggestion, and how long to wait", async () => {
  const problem = "The quota at the model provider is used up.";
  const { server, user } = start({ [ASK]: [202, { ...NOTHING, problem, retry_after: 7200 }] });
  await user.click(await button());
  await screen.findByText("There is no suggestion");
  expect(screen.getByText(`${problem} The provider asks to wait 2 hours.`)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Use this" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await vi.waitFor(() => expect(asked(server)).toHaveLength(2));
});

it("shows a refused request with a way to try again", async () => {
  const { user } = start({
    [ASK]: [
      [429, refusal("rate_limited", "Too many starts. Try again in 40 seconds.")],
      [202, { ...FOUND, reason: "" }],
    ],
  });
  await user.click(await button());
  expect((await screen.findByRole("alert")).textContent).toContain("Try again in 40 seconds.");
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await screen.findByText("Suggested: Full campaign");
  expect(screen.getByText("The model gave no reason.")).toBeTruthy();
});

it("is not offered by the offline demo, which reads no brief", async () => {
  start({ "GET /session": [200, { ...SESSION, simulated: true }] });
  await screen.findByLabelText("Goal");
  await act(() => new Promise((done) => setTimeout(done, 50)));
  expect(screen.queryByRole("button", { name: "Suggest a type" })).toBeNull();
});
