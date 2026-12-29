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
import { type Answer, SESSION, VERSION, campaignWith, contentOf, refusal } from "./test-content";

export { refusal } from "./test-content";

/** A campaign with one text, and a server that answers what a test tells it to. */

const NOW = "2026-07-01T10:00:00Z";
export const TEXT: Content = contentOf("content.article@1", {
  title: "Blog article",
  newest_version: 2,
  version: { ...VERSION, number: 2, origin: "edited", model: null },
});
const { brief, ...campaign } = campaignWith(TEXT, 2);
export const CAMPAIGN: Campaign = {
  ...campaign,
  revision: 4,
  brief: { ...brief, product_description: "Steel, 29 EUR" },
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
  old_brief: null,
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
      "GET /session": [200, SESSION],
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
