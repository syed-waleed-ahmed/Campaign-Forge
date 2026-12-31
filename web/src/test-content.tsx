import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { vi } from "vitest";
import type { Campaign, Content, Limits, Session, Version } from "./api/client";
import { createQueryClient } from "./api/queries";
import { routes } from "./app";
import texts from "./components/editor/texts.json";
import type { Data } from "./lib/places";

/** A page with one text of a campaign, and a server that answers what a test tells it to. */

const NOW = "2026-07-01T10:00:00Z";
export const EMAILS = "content.email_sequence@1";
/** A text of every kind that has a form, with its limits. A Python test keeps them up to date. */
export const TEXTS = texts as unknown as Record<string, { data: Data; limits: Limits }>;

export const VERSION: Version = {
  number: 1,
  origin: "generated",
  restored_from: null,
  note: "",
  simulated: false,
  model: "some-model",
  created_at: NOW,
  saved_by: null,
};
export const SESSION: Session = {
  user: "api_key",
  name: null,
  role: null,
  permissions: ["read", "edit", "approve", "send", "delete"],
  has_members: false,
  expires_at: null,
  provider: "groq",
  simulated: false,
  version: "0",
};

/** The optional fields of a brief that has none of them. */
export const NO_OPTIONS = {
  objective: null,
  budget: null,
  duration_weeks: null,
  key_messages: [],
  exclusions: [],
  language: null,
};

export function contentOf(kind: string, changes: Partial<Content> = {}): Content {
  const text = TEXTS[kind];
  if (!text) throw new Error(`There is no text of the kind ${kind}.`);
  return {
    id: "itm-1",
    name: "text",
    title: "Text",
    kind,
    newest_version: 1,
    outdated: false,
    outdated_by: [],
    review: "draft",
    approved_at: null,
    approved_by: null,
    critic: null,
    version: VERSION,
    html: "<p>Text</p>",
    notes: [],
    language: null,
    word_rules: { language: "en", name: "English", state: "on", message: "" },
    key_messages: [],
    platforms: ["Billboards"],
    accepted: [],
    ...text,
    ...changes,
  };
}

export function campaignWith(content: Content, version = 1): Campaign {
  const { id, name, title, kind } = content;
  return {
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
      channels: ["email", "Billboards"],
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
        id,
        name,
        title,
        kind,
        version,
        origin: "generated",
        outdated: false,
        outdated_by: [],
        review: content.review,
        simulated: false,
        critic_passed: null,
        updated_at: NOW,
      },
    ],
    created_at: NOW,
    updated_at: NOW,
    archived_at: null,
  };
}

export type Answer = [status: number, body: unknown];
export const refusal = (type: string, message: string, details: string[] = []) => ({
  error: { type, message, details },
});

const ITEM = "/campaigns/cmp-1/content/itm-1";
export const SAVE = `POST ${ITEM}/versions`;
export const CHECK = `POST ${ITEM}/check`;
export const CAMPAIGN = "GET /campaigns/cmp-1";
const VERSIONS = `GET ${ITEM}/versions`;
export const loadOf = (version: number) => `GET ${ITEM}?version=${version}`;

export interface Server {
  answers: Record<string, Answer>;
  /** The bodies that were sent, by request. */
  sent: Record<string, Data[]>;
}

/** A server with one text. It has nothing to say about a draft. */
export function serve(content: Content): Server {
  const server: Server = {
    answers: {
      "GET /session": [200, SESSION],
      [CAMPAIGN]: [200, campaignWith(content)],
      [loadOf(1)]: [200, content],
      [VERSIONS]: [200, [VERSION]],
      [CHECK]: [200, { notes: [], problems: [], key_messages: [] }],
    },
    sent: {},
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const name = `${options.method ?? "GET"} ${url.replace("/api/v2", "")}`;
      if (typeof options.body === "string") {
        (server.sent[name] ??= []).push(JSON.parse(options.body) as Data);
      }
      const [status, body] = server.answers[name] ?? [404, refusal("not_found", `No ${name}`)];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
  return server;
}

/** Saving works: the server stores what it gets as version 2, after `store` has changed it. */
export function acceptEdit(server: Server, content: Content, store = (data: Data) => data) {
  const second: Version = { ...VERSION, number: 2, origin: "edited" };
  Object.defineProperty(server.answers, SAVE, {
    configurable: true,
    get: (): Answer => {
      const data = store(server.sent[SAVE]?.at(-1)?.data as Data);
      const saved = { ...content, data, newest_version: 2, version: second };
      server.answers[loadOf(2)] = [200, saved];
      server.answers[CAMPAIGN] = [200, campaignWith(content, 2)];
      server.answers[VERSIONS] = [200, [second, VERSION]];
      return [201, saved];
    },
  });
}

/** Opens the page of the text and waits for its form, or for something else on the page. */
export async function openText(there = () => screen.findByText(/^Version 1\. /), field = "") {
  const router = createMemoryRouter(routes, { initialEntries: [`${ITEM}${field}`] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  await there();
  return userEvent.setup();
}
