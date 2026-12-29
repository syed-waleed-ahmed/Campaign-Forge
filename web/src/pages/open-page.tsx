/** For the tests of pages: opens an address of the app against answers written in the test. */
import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { type RouteObject, RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Session } from "../api/client";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";

export type Answers = Record<string, [status: number, body: unknown]>;

const SESSION: Session = {
  user: "api_key",
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};

export function refusal(type: string, message: string, details: string[] = []) {
  return { error: { type, message, details } };
}

/**
 * `sent` has every request that changed something, with its body. `pages` can be a component of
 * its own that no page has yet.
 */
export function openPage(path: string, answers: Answers, pages: RouteObject[] = routes) {
  const sent: [request: string, body: unknown][] = [];
  const all: Answers = { "GET /session": [200, SESSION], ...answers };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const method = options.method ?? "GET";
      const name = `${method} ${url.replace("/api/v2", "")}`;
      if (method !== "GET") {
        sent.push([name, typeof options.body === "string" ? JSON.parse(options.body) : null]);
      }
      const [status, body] = all[name] ?? [404, refusal("not_found", `No answer for ${name}`)];
      return Promise.resolve(
        new Response(status === 204 ? null : JSON.stringify(body), { status }),
      );
    }),
  );
  const router = createMemoryRouter(pages, { initialEntries: [path] });
  const { unmount } = render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { user: userEvent.setup(), router, sent, answers: all, unmount };
}
