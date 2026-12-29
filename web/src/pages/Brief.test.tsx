import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Campaign, CampaignType, Session } from "../api/client";
import { createQueryClient, keys } from "../api/queries";
import { routes } from "../app";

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
  },
  missing: [],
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
