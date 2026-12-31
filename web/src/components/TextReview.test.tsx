import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Note } from "../api/client";
import { CAMPAIGN, type Server, TEXT, open, refusal, serve } from "../test-campaign";

const ITEM = "/campaigns/cmp-1/content/itm-1";
const LOAD = `GET ${ITEM}?version=2`;
const CHECK = `POST ${ITEM}/check`;
const FIGURE: Note = {
  source: "figure",
  path: "sections.0.body",
  quote: "25 EUR",
  message: "Neither the brief nor the fact sheet has this price.",
  can_accept: true,
};
const review = () => screen.findByRole("region", { name: "Approval" });
const APPROVED = { ...TEXT, review: "approved", approved_at: "2026-07-02T10:00:00Z" };

it("approves the version on the page, and takes it back", async () => {
  const server = serve({
    [`POST ${ITEM}/approval`]: [200, APPROVED],
    [`DELETE ${ITEM}/approval?version=2`]: [200, TEXT],
  });
  const user = open("content/itm-1");
  const panel = await review();
  expect(within(panel).getByText("Version 2 is not approved")).toBeTruthy();
  server.answers[LOAD] = [200, APPROVED];
  await user.click(within(panel).getByRole("button", { name: "Approve version 2" }));
  await within(panel).findByText("Version 2 is approved");
  expect(server.sent).toEqual([[`POST ${ITEM}/approval`, { version: 2 }]]);
  await waitFor(() =>
    expect(document.activeElement).toBe(within(panel).getByRole("heading", { name: "Approval" })),
  );
  server.answers[LOAD] = [200, TEXT];
  await user.click(within(panel).getByRole("button", { name: "Take the approval back" }));
  await within(panel).findByText("Version 2 is not approved");
});

it("says that a newer version was saved instead of approving the wrong one", async () => {
  serve({
    [`POST ${ITEM}/approval`]: [409, refusal("conflict", "Version 3 was saved after you read this.")],
  });
  const user = open("content/itm-1");
  await user.click(within(await review()).getByRole("button", { name: "Approve version 2" }));
  await screen.findByText("Version 3 was saved after you read this.");
});

it.each([
  [["brief"], "an older brief", "The brief"],
  [["brief", "brand"], "an older brief and brand", "The brief and the brand"],
  [["sources"], "older sources", "The sources"],
  [["brief", "sources"], "an older brief and older sources", "The brief and the sources"],
])("lets a text be approved again after %j changed", async (outdated_by, older, names) => {
  serve({ [LOAD]: [200, { ...APPROVED, outdated: true, outdated_by }] });
  open("content/itm-1");
  const panel = await review();
  expect(within(panel).getByText(`Version 2 is approved, for ${older}`)).toBeTruthy();
  expect(
    within(panel).getByText(
      `${names} changed after this text was written. Approve it if it is still right.`,
    ),
  ).toBeTruthy();
  expect(within(panel).getByRole("button", { name: "Approve version 2" })).toBeTruthy();
});

it("asks for no approval of a text that nobody publishes", async () => {
  serve({ [LOAD]: [200, { ...TEXT, review: null }] });
  open("content/itm-1");
  await screen.findByRole("heading", { name: "Versions" });
  expect(screen.queryByRole("region", { name: "Approval" })).toBeNull();
});

const accepted = [{ id: "acc-1", quote: "25 EUR", everywhere: false }];

it("marks a figure as right, and takes the mark back", async () => {
  // A text without a form: its notes are beside it.
  const text = { ...TEXT, kind: "plugin.note@1" };
  const noted = { ...text, notes: [FIGURE] };
  const content = CAMPAIGN.content.map((item) => ({ ...item, kind: text.kind }));
  const server = serve({
    "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, content }],
    [LOAD]: [200, noted],
    [`POST ${ITEM}/accepted`]: [201, { ...text, accepted }],
    [`DELETE ${ITEM}/accepted/acc-1`]: [200, noted],
  });
  const user = open("content/itm-1");
  server.answers[LOAD] = [
    [200, noted],
    [200, { ...text, accepted }],
  ];
  await user.click(await screen.findByRole("button", { name: "This figure is right 25 EUR" }));
  await screen.findByText("25 EUR is marked as right.");
  expect(screen.queryByText(FIGURE.message)).toBeNull();
  expect(server.sent).toEqual([[`POST ${ITEM}/accepted`, { quote: "25 EUR" }]]);
  // The button is gone. Whoever used the keyboard is not sent back to the top of the page.
  expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Approval" }));

  server.answers[LOAD] = [200, noted];
  await user.click(screen.getByRole("button", { name: "Undo 25 EUR" }));
  await screen.findByText("25 EUR is noted again.");
  expect(screen.getByText(FIGURE.message)).toBeTruthy();
});

it("names what is marked: a property is no figure", async () => {
  const note: Note = { ...FIGURE, source: "property", quote: "leak-proof" };
  serve({ [LOAD]: [200, { ...TEXT, notes: [note] }] });
  open("content/itm-1");
  const name = "This property is right leak-proof";
  expect(await screen.findByRole("button", { name })).toBeTruthy();
});

it("offers no mark for a note that needs a change", async () => {
  const note = { ...FIGURE, source: "placeholder", quote: "TBD", can_accept: false };
  serve({ [LOAD]: [200, { ...TEXT, notes: [note] }] });
  open("content/itm-1");
  await screen.findAllByText("TBD");
  expect(screen.queryByRole("button", { name: /TBD/ })).toBeNull();
});

/** An edited text with a figure that nothing backs, as the server sees it before the mark. */
async function openDraft() {
  const text = { ...TEXT, data: { ...TEXT.data, title: "Now 25 EUR" } };
  const note = { ...FIGURE, path: "title" };
  const server: Server = serve({
    [LOAD]: [200, { ...text, notes: [note] }],
    [`POST ${ITEM}/accepted`]: [201, { ...text, accepted }],
    [`DELETE ${ITEM}/accepted/acc-1`]: [200, { ...text, notes: [note] }],
    [CHECK]: [200, { notes: [note], problems: [] }],
  });
  const user = open("content/itm-1");
  const title = await screen.findByLabelText("Title");
  await user.type(title, "!");
  return { server, user, title, text };
}
const checks = (server: Server) => server.sent.filter(([request]) => request === CHECK).length;

it("marks a figure as right in the field, also while the text is edited", async () => {
  const { server, user, title, text } = await openDraft();
  await waitFor(() => expect(checks(server)).toBe(1), { timeout: 2000 });
  expect(await screen.findByRole("heading", { name: "To check (1)" })).toBeTruthy();
  server.answers[LOAD] = [200, { ...text, accepted }];
  server.answers[CHECK] = [200, { notes: [], problems: [] }];
  await user.click(screen.getByRole("button", { name: "This figure is right 25 EUR" }));

  // The note is gone at once and not after the next check, and the focus is back in the field.
  await screen.findByText("25 EUR is marked as right.");
  expect(screen.queryByText(FIGURE.message)).toBeNull();
  expect(document.activeElement).toBe(title);
  expect((title as HTMLTextAreaElement).value).toBe("Now 25 EUR!");
  // The same value in other words can have had a note too, so the draft is checked again.
  await waitFor(() => expect(checks(server)).toBe(2), { timeout: 2000 });
});

it("notes a figure of a draft again when its mark is taken back", async () => {
  const { server, user, text } = await openDraft();
  const note = { ...FIGURE, path: "title" };
  server.answers[LOAD] = [200, { ...text, accepted }];
  server.answers[CHECK] = [200, { notes: [], problems: [] }];
  await user.click(screen.getByRole("button", { name: "This figure is right 25 EUR" }));
  const undo = await screen.findByRole("button", { name: "Undo 25 EUR" });
  server.answers[LOAD] = [200, { ...text, notes: [note] }];
  server.answers[CHECK] = [200, { notes: [note], problems: [] }];
  await user.click(undo);
  await screen.findByText("25 EUR is noted again.");
  await screen.findByRole("heading", { name: "To check (1)" }, { timeout: 2000 });
  // The draft is still a draft, so there is nothing to approve yet.
  expect(screen.getByText(/^Save your changes first/)).toBeTruthy();
});

const DOUBTS = { passed: false, score: 0.6, threshold: 0.7, run_id: "run-9", step_id: "ads" };

it("says where a text is approved that the critic of its run had doubts", async () => {
  serve({ [LOAD]: [200, { ...TEXT, critic: DOUBTS }] });
  open("content/itm-1");
  const panel = within(await review());
  const said = /The critic of the run gave this version 0\.60, below its limit of 0\.70\./;
  expect(panel.getByText(said)).toBeTruthy();
  const link = panel.getByRole("link", { name: "Read its review" });
  expect(link.getAttribute("href")).toBe("/runs/run-9/steps/ads");
  // It is advice of a model: the person can still approve.
  expect(panel.getByRole("button", { name: "Approve version 2" })).toBeTruthy();
});

it("says it without a score and a link when the run no longer has them", async () => {
  const bare = { passed: false, score: null, threshold: null, run_id: null, step_id: null };
  serve({ [LOAD]: [200, { ...TEXT, critic: bare }] });
  open("content/itm-1");
  const panel = within(await review());
  expect(panel.getByText(/gave this version a score below its limit\./)).toBeTruthy();
  expect(panel.queryByRole("link", { name: "Read its review" })).toBeNull();
});

it("says nothing of a critic that agreed, or that did not read the version", async () => {
  serve({ [LOAD]: [200, { ...TEXT, critic: { ...DOUBTS, passed: true, score: 0.9 } }] });
  open("content/itm-1");
  const panel = within(await review());
  expect(panel.getByText("Version 2 is not approved")).toBeTruthy();
  expect(panel.queryByText(/The critic of the run/)).toBeNull();
});

it("marks the text in the list that the critic had doubts about", async () => {
  const lines = CAMPAIGN.content.map((line) => ({ ...line, critic_passed: false }));
  serve({ "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, content: lines }] });
  open("content");
  expect(await screen.findByText("Critic has doubts")).toBeTruthy();
});

it("has no mark in the list for a text that no critic had doubts about", async () => {
  serve({});
  open("content");
  await screen.findByRole("link", { name: "Blog article" });
  expect(screen.queryByText("Critic has doubts")).toBeNull();
});
