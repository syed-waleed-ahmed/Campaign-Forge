import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Note } from "../api/client";
import { TEXT, open, refusal, serve } from "../test-campaign";

const ITEM = "/campaigns/cmp-1/content/itm-1";
const LOAD = `GET ${ITEM}?version=2`;
const FIGURE: Note = {
  source: "figure",
  path: "body",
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

it("lets a text be approved again after the brief changed", async () => {
  serve({ [LOAD]: [200, { ...APPROVED, outdated: true }] });
  open("content/itm-1");
  const panel = await review();
  expect(within(panel).getByText("Version 2 is approved, for an older brief")).toBeTruthy();
  expect(within(panel).getByRole("button", { name: "Approve version 2" })).toBeTruthy();
});

it("asks for no approval of a text that nobody publishes", async () => {
  serve({ [LOAD]: [200, { ...TEXT, review: null }] });
  open("content/itm-1");
  await screen.findByRole("heading", { name: "Versions" });
  expect(screen.queryByRole("region", { name: "Approval" })).toBeNull();
});

it("marks a figure as right, and takes the mark back", async () => {
  const accepted = [{ id: "acc-1", quote: "25 EUR", everywhere: false }];
  const noted = { ...TEXT, notes: [FIGURE] };
  const server = serve({
    [LOAD]: [200, noted],
    [`POST ${ITEM}/accepted`]: [201, { ...TEXT, accepted }],
    [`DELETE ${ITEM}/accepted/acc-1`]: [200, noted],
  });
  const user = open("content/itm-1");
  server.answers[LOAD] = [
    [200, noted],
    [200, { ...TEXT, accepted }],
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

it("offers no mark for a note that needs a change", async () => {
  const note = { ...FIGURE, source: "placeholder", quote: "TBD", can_accept: false };
  serve({ [LOAD]: [200, { ...TEXT, notes: [note] }] });
  open("content/itm-1");
  await screen.findByText("TBD");
  expect(screen.queryByRole("button", { name: /TBD/ })).toBeNull();
});
