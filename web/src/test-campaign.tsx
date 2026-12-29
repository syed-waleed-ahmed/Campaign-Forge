import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Campaign, Content } from "./api/client";
import type { Fact, FactSheet } from "./api/facts";
import type { LaunchCheck } from "./api/launch";
import { createQueryClient } from "./api/queries";
import { routes } from "./app";

/** A campaign with one text, and a server that answers what a test tells it to. */

const NOW = "2026-07-01T10:00:00Z";
export const CAMPAIGN: Campaign = {
  id: "cmp-1",
  name: "Summer",
  workflow: "full-campaign",
  status: "planned",
  revision: 4,
  brief: {
    product_name: "Bottle",
    product_description: "Steel, 29 EUR",
    target_audience: "Commuters",
    goal: "Orders",
    tone: "Plain",
    channels: ["email"],
  },
  missing: [],
  skip_steps: [],
  dates: { start: null, end: null },
  run: null,
  content: [
    {
      id: "itm-1",
      name: "blog",
      title: "Blog article",
      kind: "content.article@1",
      version: 2,
      origin: "edited",
      outdated: false,
      review: "draft",
      simulated: false,
      updated_at: NOW,
    },
  ],
  created_at: NOW,
  updated_at: NOW,
};
/** A text without an editor, which shows its notes and its approval all the same. */
export const TEXT: Content = {
  id: "itm-1",
  name: "blog",
  title: "Blog article",
  kind: "content.article@1",
  newest_version: 2,
  outdated: false,
  review: "draft",
  approved_at: null,
  version: {
    number: 2,
    origin: "edited",
    restored_from: null,
    note: "",
    simulated: false,
    model: null,
    created_at: NOW,
  },
  data: {},
  html: "<p>It costs 25 EUR.</p>",
  limits: {},
  notes: [],
  accepted: [],
};
export const FACT: Fact = {
  id: "fct-1",
  label: "Price",
  kind: "price",
  value: "35 EUR",
  source: "Price list",
  former: ["29 EUR"],
  revision: 2,
  updated_at: NOW,
  old_texts: [],
};
export const SHEET: FactSheet = { facts: [], given: [] };
export const CHECK: LaunchCheck = {
  status: "planned",
  revision: 4,
  next: ["active"],
  blocked: null,
  digest: "abc",
  open_points: 0,
  rules: [
    { id: "approved", name: "Every text is approved", status: "passed", unchecked: null, findings: [] },
  ],
  last_change: null,
};

export type Answer = [status: number, body: unknown];
export const refusal = (type: string, message: string, details: string[] = []) => ({
  error: { type, message, details },
});

export interface Server {
  answers: Record<string, Answer | Answer[]>;
  /** What was sent: the request and its body. */
  sent: [request: string, body: unknown][];
}

const SHEET_PAGE = "GET /campaigns/cmp-1/facts";
const LAUNCH_PAGE = "GET /campaigns/cmp-1/launch";
/** Changes that answer with the page they changed. The page says the same from then on. */
const PAGES: [change: RegExp, page: string][] = [
  [/^(POST|PUT|DELETE) .*\/facts(\/[\w-]+)?(\?.*)?$/, SHEET_PAGE],
  [/^POST .*\/status$/, LAUNCH_PAGE],
];

/** A list of answers is given one after the other. The last one stays. */
export function serve(answers: Server["answers"]): Server {
  const server: Server = {
    answers: {
      "GET /session": [
        200,
        { user: "api_key", expires_at: null, provider: "groq", simulated: false, version: "0" },
      ],
      "GET /campaigns/cmp-1": [200, CAMPAIGN],
      [SHEET_PAGE]: [200, SHEET],
      [LAUNCH_PAGE]: [200, CHECK],
      "GET /campaigns/cmp-1/content/itm-1?version=2": [200, TEXT],
      "GET /campaigns/cmp-1/content/itm-1/versions": [200, [TEXT.version]],
      ...answers,
    },
    sent: [],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const name = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      if (options.method !== "GET") {
        const body = options.body as string | undefined;
        server.sent.push([name, body ? (JSON.parse(body) as unknown) : null]);
      }
      const found = server.answers[name] ?? [404, refusal("not_found", `No answer for ${name}`)];
      const queue = found as Answer[];
      const [status, body] = Array.isArray(found[0])
        ? ((queue.length > 1 ? queue.shift() : queue[0]) as Answer)
        : (found as Answer);
      const page = status < 300 && PAGES.find(([change]) => change.test(name))?.[1];
      if (page) server.answers[page] = [200, body];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
  return server;
}

export function open(page: string) {
  const router = createMemoryRouter(routes, { initialEntries: [`/campaigns/cmp-1/${page}`] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
