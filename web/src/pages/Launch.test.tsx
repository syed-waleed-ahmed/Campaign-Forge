import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { LaunchCheck } from "../api/launch";
import { CAMPAIGN, CHECK, open, refusal, serve } from "../test-campaign";

const STATUS = "POST /campaigns/cmp-1/status";
const LAUNCH = "GET /campaigns/cmp-1/launch";
const OPEN: LaunchCheck = {
  ...CHECK,
  open_points: 1,
  rules: [
    ...CHECK.rules,
    {
      id: "complete",
      name: "Nothing is left to fill in",
      status: "findings",
      unchecked: null,
      findings: [
        {
          content_id: "itm-1",
          title: "Blog article",
          path: "sections.1.body",
          quote: "[City]",
          message: "Nobody filled this in.",
        },
      ],
    },
    {
      id: "dates",
      name: "Everything happens during the campaign",
      status: "not_checked",
      unchecked: "Enter the first and the last day.",
      findings: [],
    },
  ],
};
const ACTIVE: LaunchCheck = {
  ...OPEN,
  status: "active",
  next: ["completed", "planned"],
  last_change: {
    id: 1,
    at: "2026-07-01T10:00:00Z",
    kind: "status_changed",
    by: "person",
    fields: [],
    status: "active",
    note: "The ad tool fills it in.",
    open_points: 1,
  },
};

it("names the text and the field of every open point, and keeps the reason to go live", async () => {
  const server = serve({ [LAUNCH]: [200, OPEN], [STATUS]: [200, ACTIVE] });
  const user = open("launch");
  const rules = await screen.findByRole("region", { name: "1 open point" });
  const point = within(rules).getByText("[City]").closest("li");
  expect(point?.textContent).toBe("Blog article: Section 2, text [City] Nobody filled this in.");
  // The field has the name that the editor gives it, and the link opens the text there.
  const link = within(rules).getByRole("link", { name: "Blog article: Section 2, text" });
  expect(link.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-1#sections.1.body");
  // A rule that could not be checked does not look like one that passed.
  expect(within(rules).getByText("Enter the first and the last day.")).toBeTruthy();
  expect(within(rules).getByText("not checked")).toBeTruthy();

  await user.click(screen.getByRole("button", { name: "Go live" }));
  expect(screen.getByText("Give a reason, or close the points")).toBeTruthy();
  expect(server.sent).toEqual([]);
  const reason = screen.getByLabelText("Why do you go live with 1 open point?");
  expect(document.activeElement).toBe(reason);
  await user.type(reason, "The ad tool fills it in.");
  await user.click(screen.getByRole("button", { name: "Go live" }));

  await screen.findByRole("heading", { name: "This campaign is active" });
  expect(screen.getByText("The ad tool fills it in.")).toBeTruthy();
  expect(server.sent).toEqual([
    [STATUS, { status: "active", revision: 4, reason: "The ad tool fills it in.", check: "abc" }],
  ]);
});

it("asks for no reason when nothing is open", async () => {
  serve({ [STATUS]: [200, { ...ACTIVE, open_points: 0 }] });
  const user = open("launch");
  await screen.findByRole("heading", { name: "No open points" });
  expect(screen.queryByLabelText(/^Why/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "Go live" }));
  await screen.findByRole("heading", { name: "This campaign is active" });
});

it("shows the new result when the check changed before the click", async () => {
  const server = serve({
    [STATUS]: [409, refusal("conflict", "The launch check changed after you opened it.")],
  });
  const user = open("launch");
  await screen.findByRole("heading", { name: "No open points" });
  server.answers[LAUNCH] = [200, OPEN];
  await user.click(screen.getByRole("button", { name: "Go live" }));
  await screen.findByText("The launch check changed after you opened it.");
  await screen.findByRole("heading", { name: "1 open point" });
});

it("completes an active campaign, or sets it back", async () => {
  const server = serve({
    [LAUNCH]: [200, ACTIVE],
    [STATUS]: [200, { ...ACTIVE, status: "completed", next: ["active"] }],
  });
  const user = open("launch");
  await user.click(await screen.findByRole("button", { name: "Complete the campaign" }));
  await screen.findByRole("heading", { name: "This campaign is completed" });
  const body = { status: "completed", revision: 4, reason: "", check: null };
  expect(server.sent).toEqual([[STATUS, body]]);
});

it("says nothing about a last change before the first launch", async () => {
  const planned = { ...ACTIVE.last_change, status: "planned", note: "", open_points: null };
  serve({ [LAUNCH]: [200, { ...CHECK, last_change: planned }] });
  open("launch");
  await screen.findByRole("heading", { name: "Go live" });
  expect(screen.queryByText(/Since/)).toBeNull();
});

it("says why a campaign cannot go live", async () => {
  serve({ [LAUNCH]: [200, { ...CHECK, blocked: "A run is still writing texts." }] });
  open("launch");
  await screen.findByText("A run is still writing texts.");
  expect(screen.queryByRole("button", { name: "Go live" })).toBeNull();
});

it("has nothing to check without texts", async () => {
  serve({ [LAUNCH]: [200, { ...CHECK, digest: null, rules: [], blocked: "No texts." }] });
  open("launch");
  await screen.findByText("There is nothing to check yet");
});

it("says at the dates that the duration in the brief is another one", async () => {
  const duration_problem = "The campaign dates cover 6 weeks, but the duration is 4 weeks.";
  serve({ "GET /campaigns/cmp-1": [200, { ...CAMPAIGN, duration_problem }] });
  const user = open("launch");
  const form = await screen.findByRole("form", { name: "Campaign dates" });
  expect(within(form).getByText(duration_problem)).toBeTruthy();
  const link = within(form).getByRole("link", { name: "Open the brief" });
  expect(link.getAttribute("href")).toBe("/campaigns/cmp-1/brief");
  // It is about the saved dates, and not about the ones that are being typed.
  await user.type(within(form).getByLabelText("First day"), "2027-03-01");
  expect(within(form).queryByText(duration_problem)).toBeNull();
});

it("saves the dates of the campaign, and not in the wrong order", async () => {
  const dates = { start: "2027-03-01", end: "2027-03-31" };
  const server = serve({ "PATCH /campaigns/cmp-1": [200, { ...CAMPAIGN, dates }] });
  const user = open("launch");
  await user.type(await screen.findByLabelText("First day"), "2027-03-01");
  await user.type(screen.getByLabelText("Last day"), "2027-02-01");
  expect(screen.getByText("This is before the first day")).toBeTruthy();
  await user.clear(screen.getByLabelText("Last day"));
  await user.type(screen.getByLabelText("Last day"), "2027-03-31");
  server.answers["GET /campaigns/cmp-1"] = [200, { ...CAMPAIGN, dates }];
  await user.click(screen.getByRole("button", { name: "Save the dates" }));
  await screen.findByText("The dates are saved.");
  expect(server.sent).toEqual([["PATCH /campaigns/cmp-1", { revision: 4, dates }]]);
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "Save the dates" })).toBeNull(),
  );
});
