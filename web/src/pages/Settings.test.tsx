import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { OpenSession, Settings } from "../api/settings";
import { type Answers, openPage } from "./open-page";

const NOW = "2026-07-01T10:00:00Z";
const GEMINI = {
  name: "gemini",
  display_name: "Google Gemini",
  ready: true,
  has_model: true,
  refused: false,
  data_use_notice: "Google may use it.",
};
const SETTINGS: Settings = {
  version: "2.2.0",
  simulated: false,
  free_only: true,
  provider: GEMINI,
  fallbacks: [
    { ...GEMINI, name: "groq", display_name: "Groq", ready: false },
    { ...GEMINI, name: "openai", display_name: "OpenAI", refused: true },
    { ...GEMINI, name: "mistral", display_name: "Mistral AI", has_model: false },
  ],
  models: [
    { provider: "gemini", model: "some-model", agents: ["Copywriter", "Critic"] },
    { provider: "gemini", model: "other-model", agents: ["Marketing strategist", "Critic"] },
  ],
  problems: ["No model configured for provider 'mistral'."],
  keys: [
    { setting: "GEMINI_API_KEY", used_for: "Google Gemini", is_set: true },
    { setting: "GROQ_API_KEY", used_for: "Groq", is_set: false },
  ],
  research_tools: ["wikipedia_search"],
  call_limits: { max_tokens: 800, max_retries: 4, request_timeout_s: 60 },
  server_limits: {
    requests_per_minute: 120,
    browser_requests_per_minute: 600,
    run_starts_per_minute: 10,
    max_active_runs: 4,
  },
  budgets: [
    {
      workflow: "Full campaign",
      max_llm_calls: 60,
      max_total_tokens: 400_000,
      max_wall_seconds: 1800,
    },
  ],
  location: null,
};
const SESSIONS: OpenSession[] = [
  { started_at: NOW, expires_at: "2026-07-08T10:00:00Z", current: true },
];
const ANSWERS: Answers = {
  "GET /settings": [200, SETTINGS],
  "GET /sessions": [200, SESSIONS],
  "GET /results/sources": [200, []],
};

it("says what is set and what is missing", async () => {
  openPage("/settings", ANSWERS);
  await screen.findByText("These values are read only");
  const provider = screen.getByRole("region", { name: "Model provider" });
  expect(within(provider).getByText("Key is not set")).toBeTruthy();
  expect(within(provider).getByText("Refused, it is not free")).toBeTruthy();
  expect(within(provider).getByText("No model is set")).toBeTruthy();
  expect(screen.getByText(/^Critic: in more than one row/)).toBeTruthy();
  expect(screen.getByText("No model configured for provider 'mistral'.")).toBeTruthy();
  const keys = screen.getByRole("region", { name: "Keys" });
  expect(within(keys).getByRole("row", { name: /GEMINI_API_KEY/ }).textContent).toContain("Set");
  expect(within(keys).getByRole("row", { name: /GROQ_API_KEY/ }).textContent).toContain("Not set");
  // Folders of the server are for the user of this computer only.
  expect(screen.queryByRole("region", { name: "Your data" })).toBeNull();
});

it("names the folders of the data for the user of this computer", async () => {
  const location = { database: "D:/data/memory.db", runs: "D:/data/runs", env_file: "D:/.env" };
  openPage("/settings", { ...ANSWERS, "GET /settings": [200, { ...SETTINGS, location }] });
  const data = await screen.findByRole("region", { name: "Your data" });
  expect(within(data).getByText("D:/data/memory.db")).toBeTruthy();
  expect(screen.getByText("D:/.env")).toBeTruthy();
});

it.each([
  [{ host: "hooks.test", problem: null }, "Approved texts can go to hooks.test."],
  [{ host: null, problem: null }, "Approved texts are sent nowhere."],
  [{ host: null, problem: "No secret." }, /^Nothing is sent, because/],
])("says where approved texts go: %o", async (webhook, text) => {
  const { user } = openPage("/settings", {
    ...ANSWERS,
    "GET /webhook": [200, { ...webhook, on_approval: false }],
  });
  const part = await screen.findByRole("region", { name: "Webhook" });
  await within(part).findByText(text);
  await user.click(within(part).getByRole("link", { name: "All deliveries" }));
  await screen.findByRole("heading", { name: "Deliveries", level: 1 });
  // The navigation is a menu on a phone, and here no style says that the screen is wider.
  const settings = screen.getByRole("link", { name: "Settings", hidden: true });
  expect(settings.getAttribute("aria-current")).toBe("true");
});

it("says whether Buffer and Brevo are connected, and how to connect them", async () => {
  const problem = "CF_BREVO_API_KEY has a character that no key has.";
  openPage("/settings", {
    ...ANSWERS,
    "GET /connectors": [
      200,
      { buffer: { connected: true, problem: null }, brevo: { connected: false, problem } },
    ],
  });
  const part = await screen.findByRole("region", { name: "Buffer and Brevo" });
  await within(part).findByText("Key is set");
  within(part).getByText(problem);
  // Only for the one that is missing.
  const [link, ...more] = within(part).getAllByRole("link");
  expect(link?.getAttribute("href")).toBe("https://app.brevo.com/settings/keys/api");
  expect(link?.textContent).toMatch(/opens in a new tab/);
  expect(more).toEqual([]);
});

it("says how results can come from a service when none is set up", async () => {
  openPage("/settings", ANSWERS);
  const part = await screen.findByRole("region", { name: "Results from services" });
  expect(await within(part).findByText("CF_GA4_PROPERTY_ID")).toBeTruthy();
  expect(within(part).getByText("docs/RESULTS.md")).toBeTruthy();
});

it("says which service gives results, and what is wrong with it", async () => {
  const source = { id: "ga4", name: "Google Analytics", counts: "visits", problem: null };
  const { unmount } = openPage("/settings", {
    ...ANSWERS,
    "GET /results/sources": [200, [source]],
  });
  expect(await screen.findByText("Google Analytics is set up")).toBeTruthy();
  expect(screen.queryByText("CF_GA4_PROPERTY_ID")).toBeNull();
  unmount();
  openPage("/settings", {
    ...ANSWERS,
    "GET /results/sources": [200, [{ ...source, problem: "There is no file." }]],
  });
  expect(await screen.findByText("Google Analytics cannot be asked")).toBeTruthy();
  expect(screen.getByText("There is no file.")).toBeTruthy();
});

it("says how to get visits too when only posts and emails can be counted", async () => {
  const buffer = { id: "buffer", name: "Buffer", counts: "totals", problem: null };
  openPage("/settings", { ...ANSWERS, "GET /results/sources": [200, [buffer]] });
  const part = await screen.findByRole("region", { name: "Results from services" });
  expect(await within(part).findByText("Buffer is set up")).toBeTruthy();
  expect(within(part).getByText("CF_GA4_PROPERTY_ID")).toBeTruthy();
  expect(within(part).queryByText(/^None\./)).toBeNull();
});

it("signs out everywhere after a question", async () => {
  const { user, sent, router } = openPage("/settings", {
    ...ANSWERS,
    "DELETE /sessions": [204, null],
  });
  await user.click(await screen.findByRole("button", { name: "Sign out everywhere" }));
  const dialog = screen.getByRole("dialog", { name: "Sign out everywhere?" });
  await user.click(within(dialog).getByRole("button", { name: "Sign out everywhere" }));
  await screen.findByLabelText("API key");
  expect(sent).toEqual([["DELETE /sessions", null]]);
  expect(router.state.location.pathname).toBe("/login");
});
