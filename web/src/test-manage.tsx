/** A server and an open page for the tests of the campaign table, brands and audiences. */
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Campaign, CampaignType, Session } from "./api/client";
import { createQueryClient } from "./api/queries";
import { routes } from "./app";
import { NO_OPTIONS } from "./test-content";

const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};

const NOW = "2026-07-01T10:00:00Z";
export const TYPE: CampaignType = {
  id: "email-sequence",
  name: "Email sequence",
  description: "Emails",
  deliverables: [{ name: "email", kind: "content.email_sequence@1", title: "Email sequence" }],
  takes_brand: true,
  brief_options: [],
};
/** A campaign with one text and no brand. */
export const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: TYPE.id,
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
  skip_steps: [],
  brand: null,
  audience: null,
  dates: { start: null, end: null },
  duration_problem: null,
  run: null,
  content: [
    {
      id: "itm-1",
      name: "email",
      title: "Email sequence",
      kind: "content.email_sequence@1",
      version: 1,
      origin: "generated",
      outdated: false,
      outdated_by: [],
      review: "draft",
      simulated: false,
      updated_at: NOW,
    },
  ],
  created_at: NOW,
  updated_at: NOW,
  archived_at: null,
};

export interface Server {
  /** What it answers, by request: `"GET /brands": [200, []]`. A test may change it. */
  answers: Record<string, [status: number, body: unknown]>;
  /** Every request so far. */
  asked: string[];
  /** The last body that was sent with this request. */
  sent: (request: string) => unknown;
}

export function serve(answers: Server["answers"]): Server {
  const bodies: Record<string, unknown> = {};
  const server: Server = {
    answers: { "GET /session": [200, SESSION], ...answers },
    asked: [],
    sent: (request) => bodies[request],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const request = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      server.asked.push(request);
      if (typeof options.body === "string") bodies[request] = JSON.parse(options.body) as unknown;
      const missing = { error: { type: "not_found", message: `No answer for ${request}` } };
      const [status, body] = server.answers[request] ?? [404, missing];
      return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
    }),
  );
  return server;
}

export function open(address = "/") {
  const router = createMemoryRouter(routes, { initialEntries: [address] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { router, user: userEvent.setup() };
}
