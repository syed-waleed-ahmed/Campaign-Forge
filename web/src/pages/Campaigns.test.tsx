import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { CampaignSummary, Session } from "../api/client";
import type { Attention } from "../api/manage";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";

const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};
const NOW = "2026-07-01T10:00:00Z";

function row(id: string, part: Partial<CampaignSummary> = {}): CampaignSummary {
  return {
    id,
    name: `Campaign ${id}`,
    product: "Bottle",
    workflow: "email-sequence",
    status: "planned",
    run_status: "completed",
    items: 2,
    outdated: 0,
    created_at: NOW,
    updated_at: NOW,
    archived_at: null,
    ...part,
  };
}

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
let asked: string[];

beforeEach(() => {
  asked = [];
  answers = {
    "GET /session": [200, SESSION],
    "GET /campaign-types": [
      200,
      [{ id: "email-sequence", name: "Email sequence", description: "", deliverables: [] }],
    ],
    "GET /attention": [200, []],
    "GET /campaigns?sort=updated": [200, { campaigns: [row("a"), row("b")], next: null }],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const request = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      asked.push(request);
      const missing = { error: { type: "not_found", message: `No answer for ${request}` } };
      const [status, body] = answers[request] ?? [404, missing];
      return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
    }),
  );
});

function open(address = "/") {
  const router = createMemoryRouter(routes, { initialEntries: [address] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, user: userEvent.setup() };
}

const names = () =>
  within(screen.getByRole("table"))
    .getAllByRole("link")
    .map((link) => link.textContent);

it("shows what the address says, and writes the filters into it", async () => {
  answers["GET /campaigns?sort=name&search=bottle&workflow=email-sequence&status=draft"] = [
    200,
    { campaigns: [row("a")], next: null },
  ];
  answers["GET /campaigns?sort=name&search=bottle&archived=true"] = [
    200,
    { campaigns: [], next: null },
  ];
  const { router, user } = open("/?search=bottle&status=draft&type=email-sequence&sort=name");
  await screen.findByRole("table");
  expect(names()).toEqual(["Campaign a"]);
  expect(screen.getByLabelText<HTMLInputElement>("Search name or product").value).toBe("bottle");
  await user.selectOptions(screen.getByLabelText("Type"), "");
  await user.selectOptions(screen.getByLabelText("Status"), "archived");
  expect(await screen.findByText("No campaign matches.")).toBeTruthy();
  expect(router.state.location.search).toBe("?search=bottle&status=archived&sort=name");
  await user.click(screen.getByRole("button", { name: "Show all campaigns" }));
  await waitFor(() => expect(router.state.location.search).toBe("?sort=name"));
  expect(screen.getByLabelText<HTMLInputElement>("Search name or product").value).toBe("");
});

it("searches once after the typing, and follows the back button", async () => {
  answers["GET /campaigns?sort=updated&search=eco"] = [200, { campaigns: [row("b")], next: null }];
  const { router, user } = open("/");
  await screen.findByRole("table");
  const search = screen.getByLabelText<HTMLInputElement>("Search name or product");
  await user.type(search, "eco ");
  await waitFor(() => expect(names()).toEqual(["Campaign b"]));
  expect(search.value).toBe("eco ");
  expect(asked.filter((request) => request.includes("search="))).toHaveLength(1);
  await user.selectOptions(screen.getByLabelText("Status"), "draft");
  await waitFor(() => expect(router.state.location.search).toContain("draft"));
  await act(() => router.navigate(-1));
  await waitFor(() => expect(router.state.location.search).toBe("?search=eco"));
  expect(search.value).toBe("eco ");
});

it("shows a campaign once when a later page brings its newer state", async () => {
  answers["GET /campaigns?sort=updated"] = [
    200,
    { campaigns: [row("a", { name: "Old name" }), row("b")], next: "x" },
  ];
  answers["GET /campaigns?sort=updated&cursor=x"] = [
    200,
    { campaigns: [row("a", { name: "New name" }), row("c")], next: null },
  ];
  const { user } = open("/");
  await user.click(await screen.findByRole("button", { name: "Show more" }));
  await waitFor(() => expect(names()).toEqual(["Campaign b", "New name", "Campaign c"]));
});

it("lists what needs the person only when there is something", async () => {
  const first = open("/");
  await screen.findByRole("table");
  expect(screen.queryByText("Needs you now")).toBeNull();
  first.router.dispose();
});

it("names the reason and links to the campaign", async () => {
  const entry = (number: number, part: Partial<Attention>): Attention => ({
    campaign_id: `cmp-${number}`,
    name: `Waiting ${number}`,
    reason: "outdated",
    detail: null,
    outdated: 1,
    since: NOW,
    ...part,
  });
  answers["GET /attention"] = [
    200,
    [
      entry(0, { reason: "approval" }),
      entry(1, { reason: "paused", detail: "rate limited" }),
      entry(2, { reason: "failed", outdated: 2 }),
      entry(3, { reason: "interrupted" }),
      entry(4, {}),
      entry(5, { outdated: 2 }),
    ],
  ];
  const { user } = open("/");
  const list = within(await screen.findByRole("region", { name: "Needs you now" }));
  expect(list.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "Waiting 0 The run waits for your approval.",
    "Waiting 1 The run is paused: rate limited.",
    "Waiting 2 The run failed.",
    "Waiting 3 The server stopped during the run.",
    "Waiting 4 1 text answers an older brief.",
  ]);
  expect(list.getByRole("link", { name: "Waiting 1" }).getAttribute("href")).toBe(
    "/campaigns/cmp-1/content",
  );
  await user.click(list.getByRole("button", { name: "Show all 6" }));
  expect(list.getAllByRole("listitem")).toHaveLength(6);
});

/** Choose an action of the first row. jsdom cannot open the menu; the browser tests do. */
async function choose(label: string) {
  const { user } = open("/");
  const table = await screen.findByRole("table");
  const [first] = within(table).getAllByRole("button", { name: label, hidden: true });
  if (!first) throw new Error(`There is no ${label}.`);
  await user.click(first);
  return user;
}

it("says what will be gone, and keeps the campaign if the server refuses", async () => {
  answers["GET /campaigns/a/extent"] = [200, { texts: 2, versions: 5, runs: 1 }];
  answers["DELETE /campaigns/a"] = [
    409,
    { error: { type: "conflict", message: "A run is active for this campaign." } },
  ];
  const user = await choose("Delete...");
  const dialog = within(await screen.findByRole("dialog", { name: 'Delete "Campaign a"?' }));
  expect(
    await dialog.findByText(/^This deletes the brief, 2 texts with 5 versions and the record of/),
  ).toBeTruthy();
  await user.click(dialog.getByRole("button", { name: "Delete for good" }));
  expect(await dialog.findByText("A run is active for this campaign.")).toBeTruthy();
  answers["DELETE /campaigns/a"] = [204, null];
  answers["GET /campaigns?sort=updated"] = [200, { campaigns: [row("b")], next: null }];
  await user.click(dialog.getByRole("button", { name: "Delete for good" }));
  expect(await screen.findByText('"Campaign a" was deleted.')).toBeTruthy();
  await waitFor(() => expect(names()).toEqual(["Campaign b"]));
});

it("archives at once and offers to undo it", async () => {
  const archived = { ...row("a"), archived_at: NOW, content: [], brief: {} };
  answers["POST /campaigns/a/archive"] = [200, archived];
  answers["POST /campaigns/a/unarchive"] = [200, { ...archived, archived_at: null }];
  const user = await choose("Archive");
  expect(await screen.findByText('"Campaign a" is in the archive.')).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Undo" }));
  expect(await screen.findByText('"Campaign a" is back in the table.')).toBeTruthy();
});
