import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Brand } from "../../api/brands";
import type { CriticRecord, Learning, Suggestions, Writing } from "../../api/learning";
import { type Answers, openPage, refusal } from "../../pages/open-page";
import { EditReport } from "./EditReport";
import { WordSuggestions } from "./WordSuggestions";

const WRITING: Writing = {
  agent_id: "copywriter",
  agent: "Copywriter",
  prompt_version: "4",
  models: ["some-model"],
  approved: 12,
  unchanged: 5,
  written_again: 2,
  words: 9120,
  kept: 8412,
  share: 8412 / 9120,
};
const CRITIC: CriticRecord = {
  kind: "content.core_copy@1",
  title: "Core copy",
  texts: 12,
  passed_kept: 6,
  passed_changed: 2,
  failed_kept: 1,
  failed_changed: 3,
  disagreements: 3,
  often: false,
};

function openReport(report: Learning | [number, unknown]) {
  const answer: Answers[string] = Array.isArray(report) ? report : [200, report];
  return openPage("/", { "GET /learning": answer }, [{ path: "/", element: <EditReport /> }]);
}
const row = (name: RegExp) => screen.findByRole("row", { name });

it("shows how much was kept, always with the counts", async () => {
  openReport({
    needed: 10,
    writing: [WRITING, { ...WRITING, prompt_version: "3", approved: 3, share: null }],
    critic: [],
  });
  const enough = within(await row(/Prompt version 4/));
  expect(enough.getByText(/^92%/)).toBeTruthy();
  expect(enough.getByText("8,412 of 9,120 words")).toBeTruthy();
  expect(enough.getByText("5 without a change")).toBeTruthy();
  const few = await row(/Prompt version 3/);
  expect(within(few).getByText("Not enough yet: 3 of 10 texts")).toBeTruthy();
  expect(few.textContent).not.toContain("%");
  expect(screen.queryByText("Do you agree with the critic?")).toBeNull();
});

it("says when the critic and the person often disagree", async () => {
  openReport({
    needed: 10,
    writing: [WRITING],
    critic: [
      CRITIC,
      { ...CRITIC, kind: "b", title: "Ads", passed_changed: 6, disagreements: 7, often: true },
      { ...CRITIC, kind: "c", title: "Article", texts: 4, passed_changed: 0, failed_kept: 0,
        disagreements: 0, often: null },
    ],
  });
  expect(within(await row(/Core copy/)).getByText("You agree on 9 of 12 texts")).toBeTruthy();
  const ads = within(await row(/Ads/));
  expect(ads.getByText("You often disagree: on 7 of 12 texts")).toBeTruthy();
  expect(ads.getByText("Passed, but you changed more or had it written again: 6")).toBeTruthy();
  expect(ads.getByText("Not passed, but you approved it nearly as it was: 1")).toBeTruthy();
  const article = within(await row(/Article/));
  expect(article.getByText("Not enough yet: 4 of 10 texts")).toBeTruthy();
  expect(article.getByText("Judged alike: 4")).toBeTruthy();
});

it("says what to do while there is nothing to count", async () => {
  openReport({ needed: 10, writing: [], critic: [] });
  await screen.findByText(/Nothing to count yet/);
  expect(screen.queryByRole("table")).toBeNull();
});

it("can be asked again after an error", async () => {
  const { user, answers } = openReport([400, refusal("bad_request", "The database is locked.")]);
  await screen.findByText("The database is locked.");
  answers["GET /learning"] = [200, { needed: 10, writing: [WRITING], critic: [] }];
  await user.click(screen.getByRole("button", { name: "Try again" }));
  await row(/Copywriter/);
});

// --------------------------------------------------------------- Suggestions

const PATH = "/brands/ecosip/suggestions";
const FOUND: Suggestions = {
  edited: 6,
  needed: 4,
  suggestions: [
    {
      term: "groundbreaking",
      texts: 4,
      seen_in: 5,
      campaigns: 3,
      examples: [
        {
          campaign_id: "cmp-1",
          campaign: "Summer",
          content_id: "itm-1",
          title: "Core copy",
          version: 2,
          approved_version: 3,
        },
      ],
    },
  ],
};
const NONE: Suggestions = { ...FOUND, suggestions: [] };
const BRAND: Brand = {
  id: "ecosip",
  version: "v1",
  profile: { name: "EcoSip", voice: "Plain.", audience: "", visual_style: "" },
  campaigns: 3,
  updated_at: "2026-07-01T10:00:00Z",
};

function openSuggestions(answers: Answers) {
  return openPage("/", { [`GET ${PATH}`]: [200, FOUND], ...answers }, [
    { path: "/", element: <WordSuggestions brand={BRAND} unsaved={false} /> },
  ]);
}
const press = (name: string) => screen.findByRole("button", { name });

it("bans a suggested word only when the person says so", async () => {
  const { user, sent, answers } = openSuggestions({ [`POST ${PATH}`]: [200, NONE] });
  await screen.findByText("Removed from 4 of 5 texts in 3 campaigns");
  await user.click(screen.getByText("Show where"));
  const link = screen.getByRole("link", { name: "Summer: Core copy" });
  expect(link.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-1?compare=2");
  expect(sent).toEqual([]);
  // What it does to the texts is said before, also to who does not see the page.
  const ban = await press('Ban "groundbreaking"');
  const effect = document.getElementById(ban.getAttribute("aria-describedby") ?? "");
  expect(effect?.textContent).toBe(
    "Banning a word changes the brand. The texts that its 3 campaigns have now are outdated " +
      "then, also the approved ones, until you generate or approve them again.",
  );
  answers[`GET ${PATH}`] = [200, NONE];
  await user.click(ban);
  await screen.findByText('"groundbreaking" is a banned word of this brand now.');
  expect(sent).toEqual([[`POST ${PATH}`, { term: "groundbreaking", decision: "accept" }]]);
  await screen.findByText("There is nothing to suggest now.");
  await waitFor(() => expect(document.activeElement?.id).toBe("suggested-words"));
});

it("rejects a suggested word", async () => {
  const { user, sent } = openSuggestions({ [`POST ${PATH}`]: [200, NONE] });
  await user.click(await press('Reject "groundbreaking"'));
  await screen.findByText('"groundbreaking" will not be suggested again.');
  expect(sent).toEqual([[`POST ${PATH}`, { term: "groundbreaking", decision: "reject" }]]);
});

it("says why a word could not be banned, and loads the list again", async () => {
  const limit = "This brand has 25 banned words, which is the limit. Remove one.";
  const { user, answers } = openSuggestions({
    [`POST ${PATH}`]: [422, refusal("invalid_edit", "The edit was not accepted", [limit])],
  });
  const ban = await press('Ban "groundbreaking"');
  answers[`GET ${PATH}`] = [200, NONE];
  await user.click(ban);
  await screen.findByText(limit);
  await screen.findByText("There is nothing to suggest now.");
});

it("says how many texts are missing", async () => {
  openSuggestions({ [`GET ${PATH}`]: [200, { ...NONE, edited: 3 }] });
  await screen.findByText("Not enough yet: you removed words from 3 of 4 texts.");
});

it("can be asked again when the suggestions do not load", async () => {
  const { user, answers } = openSuggestions({
    [`GET ${PATH}`]: [404, refusal("not_found", "Brand 'ecosip' not found.")],
  });
  await screen.findByText("Brand 'ecosip' not found.");
  answers[`GET ${PATH}`] = [200, FOUND];
  await user.click(await press("Try again"));
  await screen.findByText("groundbreaking");
});
