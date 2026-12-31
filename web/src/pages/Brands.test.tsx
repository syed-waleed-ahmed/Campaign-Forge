import { readFileSync } from "node:fs";
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import {
  BRAND_LISTS,
  BRAND_TEXTS,
  type Brand,
  DISCLAIMERS_LIMIT,
  DISCLAIMER_LIMIT,
} from "../api/brands";
import { brandForm, brandProblems, brandProfile } from "../lib/brand";
import { open, serve } from "../test-manage";

const BRAND: Brand = {
  id: "ecosip",
  version: "v1",
  profile: {
    name: "EcoSip",
    voice: "Plain and warm.",
    audience: "",
    visual_style: "",
    banned_terms: ["cheap", "best"],
  },
  campaigns: 2,
  updated_at: "2026-07-01T10:00:00Z",
};
const refusal = (message: string) => ({ error: { type: "conflict", message } });
const CONFLICT: [number, unknown] = [409, refusal("Your change was not saved.")];
const BY_ADA =
  "The brand was changed by Ada Kern after you opened it. Your change was not saved.";

it("uses the limits that the server enforces", () => {
  interface Schema {
    maxLength?: number;
    maxItems?: number;
    items?: Schema;
    properties: Record<string, Schema>;
  }
  const file = readFileSync("../docs/openapi.json", "utf8");
  const { components } = JSON.parse(file) as { components: { schemas: Record<string, Schema> } };
  const brand = components.schemas["BrandProfile"]?.properties ?? {};
  for (const [name, length] of Object.entries(BRAND_TEXTS)) {
    expect(brand[name]?.maxLength).toBe(length);
  }
  for (const [name, { entries, length }] of Object.entries(BRAND_LISTS)) {
    expect([brand[name]?.maxItems, brand[name]?.items?.maxLength]).toEqual([entries, length]);
  }
  expect(brand["disclaimers"]?.maxItems).toBe(DISCLAIMERS_LIMIT);
  expect(components.schemas["Disclaimer"]?.properties["text"]?.maxLength).toBe(DISCLAIMER_LIMIT);
});

it("turns lines into lists and back, and names what the server would refuse", () => {
  const form = brandForm(BRAND.profile);
  expect(form.banned_terms).toBe("cheap\nbest");
  const saved = brandProfile({
    ...form,
    banned_terms: " cheap \n\nbest\n",
    disclaimers: [
      { text: " Hand wash only. ", required_in: ["email"] },
      { text: " ", required_in: [] },
    ],
  });
  expect(saved.banned_terms).toEqual(["cheap", "best"]);
  expect(saved.disclaimers).toEqual([{ text: "Hand wash only.", required_in: ["email"] }]);
  expect(brandProblems(form)).toEqual({});
  expect(
    brandProblems({
      ...form,
      name: " ",
      voice: "x".repeat(601),
      values: Array.from({ length: 9 }, (_, number) => `Value ${number}`).join("\n"),
      tone_words: "y".repeat(61),
      preferred_terms: "Cheap",
    }),
  ).toEqual({
    name: "The brand needs a name",
    voice: "1 character over the limit",
    values: "9 lines, 8 fit",
    tone_words: `"${"y".repeat(30)}..." is over 60 characters`,
    banned_terms: '"cheap" is also in the list of words to use',
  });
});

it("lists the brands, or says what one is for", async () => {
  const server = serve({ "GET /brands": [200, []] });
  open("/brands");
  expect(await screen.findByText("No brands yet")).toBeTruthy();
  server.answers["GET /brands"] = [200, [BRAND]];
  open("/brands");
  const link = await screen.findByRole("link", { name: "EcoSip" });
  expect(link.getAttribute("href")).toBe("/brands/ecosip");
  expect(link.closest("tr")?.textContent).toContain("2 campaigns");
});

it("saves a new brand and goes to its page", async () => {
  const server = serve({ "POST /brands": [201, { ...BRAND, campaigns: 0 }] });
  const { router, user } = open("/brands/new");
  await user.click(await screen.findByRole("button", { name: "Save the brand" }));
  expect(document.activeElement).toBe(screen.getByLabelText("Name"));
  expect(server.asked).not.toContain("POST /brands");
  await user.type(screen.getByLabelText("Name"), "EcoSip");
  await user.type(screen.getByLabelText("Voice"), "Plain and warm.");
  await user.type(screen.getByLabelText("Banned words"), "cheap\nbest");
  await user.click(screen.getByRole("button", { name: "Add a sentence" }));
  await user.type(screen.getByLabelText("Sentence 1"), "Hand wash only.");
  await user.click(screen.getByLabelText("Emails"));
  server.answers["GET /brands/ecosip"] = [200, { ...BRAND, campaigns: 0 }];
  await user.click(screen.getByRole("button", { name: "Save the brand" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/brands/ecosip"));
  expect(server.sent("POST /brands")).toMatchObject({
    name: "EcoSip",
    banned_terms: ["cheap", "best"],
    disclaimers: [{ text: "Hand wash only.", required_in: ["email"] }],
  });
  expect(screen.queryByText("Leave without saving?")).toBeNull();
});

it("does not overwrite a brand that was changed in another window", async () => {
  const server = serve({
    "GET /brands/ecosip": [200, BRAND],
    "PUT /brands/ecosip": CONFLICT,
  });
  const { user } = open("/brands/ecosip");
  await user.type(await screen.findByLabelText("Voice"), " Mine.");
  const theirs = { ...BRAND, version: "v2", profile: { ...BRAND.profile, voice: "Theirs." } };
  server.answers["GET /brands/ecosip"] = [200, theirs];
  // In a team, the server says who it was.
  server.answers["PUT /brands/ecosip"] = [409, refusal(BY_ADA)];
  await user.click(screen.getByRole("button", { name: "Save the brand" }));
  expect(await screen.findByText("This brand was changed after you opened it")).toBeTruthy();
  expect(screen.getByText(`${BY_ADA} Your changes are on this page only.`)).toBeTruthy();
  expect(screen.getByLabelText<HTMLTextAreaElement>("Voice").value).toBe("Plain and warm. Mine.");
  server.answers["PUT /brands/ecosip"] = [200, { ...theirs, version: "v3" }];
  await user.click(screen.getByRole("button", { name: "Save what is on this page" }));
  expect(await screen.findByText("Saved.")).toBeTruthy();
  expect(server.sent("PUT /brands/ecosip")).toMatchObject({
    base: "v2",
    profile: { voice: "Plain and warm. Mine." },
  });
});

it("says that another brand has the name", async () => {
  serve({ "GET /brands/ecosip": [200, BRAND], "PUT /brands/ecosip": CONFLICT });
  const { user } = open("/brands/ecosip");
  await user.type(await screen.findByLabelText("Name"), "2");
  await user.click(screen.getByRole("button", { name: "Save the brand" }));
  expect(await screen.findByText("Your change was not saved.")).toBeTruthy();
  expect(screen.queryByText("This brand was changed after you opened it")).toBeNull();
});

it("says who uses a brand before it deletes it", async () => {
  const server = serve({
    "GET /brands/ecosip": [200, BRAND],
    "DELETE /brands/ecosip": [204, null],
  });
  const { router, user } = open("/brands/ecosip");
  await user.click(await screen.findByRole("button", { name: "Delete..." }));
  const dialog = within(screen.getByRole("dialog", { name: 'Delete "EcoSip"?' }));
  expect(dialog.getByText(/^2 campaigns use it\./)).toBeTruthy();
  server.answers["GET /brands"] = [200, []];
  await user.click(dialog.getByRole("button", { name: "Delete for good" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/brands"));
});

const SUGGESTED = {
  edited: 4,
  needed: 4,
  suggestions: [{ term: "clever", texts: 4, seen_in: 4, campaigns: 2, examples: [] }],
};
const WORDS = "/brands/ecosip/suggestions";

it("shows a word that was banned beside the form in the form", async () => {
  const server = serve({
    "GET /brands/ecosip": [200, BRAND],
    [`GET ${WORDS}`]: [200, SUGGESTED],
    [`POST ${WORDS}`]: [200, { ...SUGGESTED, suggestions: [] }],
    "PUT /brands/ecosip": [200, { ...BRAND, version: "v3" }],
  });
  const { user } = open("/brands/ecosip");
  const ban = await screen.findByRole("button", { name: 'Ban "clever"' });
  const profile = { ...BRAND.profile, banned_terms: ["cheap", "best", "clever"] };
  server.answers["GET /brands/ecosip"] = [200, { ...BRAND, version: "v2", profile }];
  server.answers[`GET ${WORDS}`] = [200, { ...SUGGESTED, suggestions: [] }];
  await user.click(ban);
  const words = screen.getByLabelText<HTMLTextAreaElement>("Banned words");
  await waitFor(() => expect(words.value).toBe("cheap\nbest\nclever"));
  // Saving the form is no conflict then, and does not take the word out again.
  await user.type(screen.getByLabelText("Voice"), " Short.");
  await user.click(screen.getByRole("button", { name: "Save the brand" }));
  expect(await screen.findByText("Saved.")).toBeTruthy();
  expect(server.sent("PUT /brands/ecosip")).toMatchObject({
    base: "v2",
    profile: { banned_terms: ["cheap", "best", "clever"] },
  });
});

it("bans no word while the form has changes that are not saved", async () => {
  serve({ "GET /brands/ecosip": [200, BRAND], [`GET ${WORDS}`]: [200, SUGGESTED] });
  const { user } = open("/brands/ecosip");
  const ban = await screen.findByRole<HTMLButtonElement>("button", { name: 'Ban "clever"' });
  expect(ban.disabled).toBe(false);
  await user.type(screen.getByLabelText("Voice"), "!");
  expect(ban.disabled).toBe(true);
  expect(screen.getByText("Save your changes to the brand before you ban a word.")).toBeTruthy();
  expect(
    screen.getByRole<HTMLButtonElement>("button", { name: 'Reject "clever"' }).disabled,
  ).toBe(false);
  await user.type(screen.getByLabelText("Voice"), "{Backspace}");
  expect(ban.disabled).toBe(false);
});
