import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { CampaignType, Session } from "../api/client";
import { createQueryClient } from "../api/queries";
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
  brief_options: ["objective", "duration_weeks", "key_messages", "exclusions", "language"],
};
const ANSWERS: Record<string, unknown> = {
  "/api/v2/session": SESSION,
  "/api/v2/campaign-types": [TYPE],
};

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(new Response(JSON.stringify(ANSWERS[url] ?? null), { status: 200 })),
    ),
  );
});

async function openForm() {
  const router = createMemoryRouter(routes, { initialEntries: ["/campaigns/new/brief"] });
  render(
    <QueryClientProvider client={createQueryClient()}>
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
