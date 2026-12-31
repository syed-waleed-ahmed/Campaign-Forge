import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Session, Turn } from "../api/client";
import { TEXT, open, refusal, serve } from "../test-campaign";
import { SESSION } from "../test-content";
import type { Permission, Role } from "./may";

/** What somebody sees who may not do everything. The server refuses the rest anyway. */

const ITEM = "/campaigns/cmp-1/content/itm-1";
const as = (role: Role, ...permissions: Permission[]): [number, Session] => [
  200,
  { ...SESSION, user: "member", name: "Bea Klein", role, permissions, has_members: true },
];
const EDITOR = as("editor", "read", "edit");
const VIEWER = as("viewer", "read");
const APPROVER = as("approver", "read", "edit", "approve", "send");
const review = () => screen.findByRole("region", { name: "Approval" });
const READS_ONLY = "You can read everything here, but not change it.";
const NOT_CHANGED = "A viewer can read everything, but not change it.";

it("tells an editor who approves a text, and lets the editor write", async () => {
  serve({ "GET /session": EDITOR });
  open("content/itm-1");
  const panel = await review();
  expect(within(panel).getByText("An approver has to approve this.")).toBeTruthy();
  expect(within(panel).queryByRole("button")).toBeNull();
  expect((await screen.findAllByRole("textbox")).length).toBeGreaterThan(1);
  expect(screen.queryByText(READS_ONLY)).toBeNull();
});

it("says who approved a text, and gives an editor no way to take it back", async () => {
  const approved = { review: "approved", approved_at: "2026-07-02T10:00:00Z", approved_by: "Ada" };
  serve({ "GET /session": EDITOR, [`GET ${ITEM}?version=2`]: [200, { ...TEXT, ...approved }] });
  open("content/itm-1");
  const panel = await review();
  expect(within(panel).getByText(/^By Ada,/)).toBeTruthy();
  expect(within(panel).queryByRole("button")).toBeNull();
});

it("shows a viewer the text without a form", async () => {
  serve({ "GET /session": VIEWER });
  open("content/itm-1");
  await review();
  expect(screen.getByText(READS_ONLY)).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button", { name: /^(Save|Approve|Restore|Change this)/ })).toBeNull();
});

it("keeps what is typed in a text when the role only reads from now on", async () => {
  serve({
    "GET /session": [EDITOR, VIEWER],
    [`POST ${ITEM}/versions`]: [403, refusal("forbidden", NOT_CHANGED)],
  });
  const user = open("content/itm-1");
  const [field] = await screen.findAllByRole("textbox");
  await user.type(field as HTMLElement, " and more");
  await user.click(screen.getByRole("button", { name: "Save as version 3" }));
  await screen.findByText(NOT_CHANGED);
  await screen.findByText(READS_ONLY);
  expect((field as HTMLInputElement).value).toMatch(/ and more$/);
  expect(document.contains(field as HTMLElement)).toBe(true);
});

it("keeps what is typed in a brief when the role only reads from now on", async () => {
  serve({
    "GET /session": [EDITOR, VIEWER],
    "GET /campaign-types": [200, []],
    "PATCH /campaigns/cmp-1": [403, refusal("forbidden", NOT_CHANGED)],
  });
  const user = open("brief");
  await user.type(await screen.findByLabelText("Goal"), " and visits");
  await screen.findByText(READS_ONLY, undefined, { timeout: 3000 });
  expect(screen.getByText(new RegExp(NOT_CHANGED))).toBeTruthy();
  expect(screen.getByLabelText("Goal")).toHaveProperty("value", "Orders and visits");
});

it("shows the dates and the status of a campaign to somebody who cannot change them", async () => {
  serve({ "GET /session": VIEWER });
  open("launch");
  expect(await screen.findByText("Only an approver can change this.")).toBeTruthy();
  expect(screen.queryByLabelText("First day")).toBeNull();
  expect(screen.queryByRole("button", { name: /^(Save|Set)/ })).toBeNull();
});

it("shows a viewer the conversation with the assistant, and no way to ask", async () => {
  const turn: Turn = {
    id: "trn-1",
    question: "What is the tone?",
    asked_by: "Ada",
    about: null,
    state: "failed",
    answer: "",
    error: "The model did not answer.",
    retry_after: null,
    refused: [],
    unknown_numbers: [],
    proposals: [],
    model: null,
    simulated: false,
    created_at: "2026-07-01T10:00:00Z",
  };
  serve({
    "GET /session": VIEWER,
    "GET /campaigns/cmp-1/assistant": [200, { turns: [turn], older: 0, expected_calls: 1 }],
  });
  const user = open("content/itm-1");
  await user.click(await screen.findByRole("button", { name: "Assistant" }));
  const panel = await screen.findByRole("region", { name: "Assistant" });
  expect(await within(panel).findByText(turn.question)).toBeTruthy();
  expect(within(panel).getByText("Only an editor can ask the assistant.")).toBeTruthy();
  expect(within(panel).queryByRole("textbox")).toBeNull();
  const buttons = within(panel).getAllByRole("button");
  expect(buttons.map((button) => button.textContent)).toEqual(["Close"]);
});

it("learns from a refusal that the role is another one now", async () => {
  const message = "Only an approver or an owner can decide this.";
  serve({
    "GET /session": [APPROVER, EDITOR],
    [`POST ${ITEM}/approval`]: [403, refusal("forbidden", message)],
  });
  const user = open("content/itm-1");
  const panel = await review();
  await user.click(within(panel).getByRole("button", { name: "Approve version 2" }));
  await within(panel).findByText("An approver has to approve this.");
  await waitFor(() => expect(within(panel).queryByRole("button")).toBeNull());
});
