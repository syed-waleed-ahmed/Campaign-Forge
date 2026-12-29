import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { it, vi } from "vitest";
import type { Session } from "../api/client";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";

const SESSION: Session = {
  user: "local",
  expires_at: null,
  provider: "fake",
  simulated: true,
  version: "0",
};
const REFUSED = { error: { type: "unauthorized", message: "This sign-in link was used.", details: [] } };

function openUsedLink(session: [status: number, body: unknown]) {
  const answers: Record<string, [status: number, body: unknown]> = {
    "POST /session": [401, REFUSED],
    "GET /session": session,
    "GET /campaigns": [200, { campaigns: [], next: null }],
    "GET /campaign-types": [200, []],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const [status, body] = answers[`${options.method ?? "GET"} ${url.replace("/api/v2", "")}`] ?? [
        404,
        null,
      ];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
  const router = createMemoryRouter(routes, { initialEntries: ["/login#token=used"] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

it("opens the app for a used link if this browser is signed in already", async () => {
  openUsedLink([200, SESSION]);
  await screen.findByRole("heading", { name: "Campaigns" });
});

it("says that a used link does not sign in", async () => {
  openUsedLink([401, REFUSED]);
  await screen.findByText("You are not signed in");
  await screen.findByText("This sign-in link was used.");
});
