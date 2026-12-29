import { expect, it } from "vitest";
import { TEXTS } from "../test-content";
import { FORMS, type Items, type Part, blankItem, named, placeLabel } from "./forms";
import { BLANK, findProblems } from "./limits";
import { listAt, put } from "./places";

/** The rules that the fields of a form are about. */
function rulesOf(parts: Part[], path = ""): string[] {
  return named(parts).flatMap((part) => {
    const rule = path + part.name;
    if (part.part === "share") return [];
    if (part.part === "items") return [rule, ...rulesOf(part.parts, `${rule}[].`)];
    return part.part === "lines" || part.part === "words" ? [rule, `${rule}[]`] : [rule];
  });
}

it("has a form for every kind of text", () => {
  expect(Object.keys(FORMS).sort()).toEqual(Object.keys(TEXTS).sort());
});

it.each(Object.entries(TEXTS))("has every field of the contract and no other: %s", (kind, text) => {
  expect(rulesOf(FORMS[kind] ?? []).sort()).toEqual(Object.keys(text.limits.fields).sort());
});

it.each(Object.entries(TEXTS))("offers the choices of the contract: %s", (kind, text) => {
  const check = (parts: Part[], path: string) => {
    for (const part of named(parts)) {
      if (part.part === "items") check(part.parts, `${path}${part.name}[].`);
      const choices = text.limits.fields[path + part.name]?.choices ?? [];
      expect(part.part === "choice" ? Object.keys(part.options) : []).toEqual(choices);
    }
  };
  check(FORMS[kind] ?? [], "");
});

it.each(Object.entries(TEXTS))("adds items that only need to be filled in: %s", (kind, text) => {
  const lists = named(FORMS[kind] ?? []).filter((part): part is Items => part.part === "items");
  for (const list of lists) {
    const items = listAt(text.data, list.name).slice(0, 2);
    const data = put(text.data, list.name, [...items, blankItem(list, items, text.data)]);
    expect([...new Set(Object.values(findProblems(data, text.limits)))]).toEqual([BLANK]);
  }
});

it("starts a new item where the last one ended", () => {
  const [, posts] = FORMS["content.social@1"] ?? [];
  const last = { platform: "X", day: 9, format: "Post", caption: "Text", hashtags: ["#a"], week: 2 };
  expect(blankItem(posts as Items, [last], {})).toEqual({
    platform: "X",
    day: 9,
    format: "Post",
    caption: "",
    hashtags: [],
    visual_idea: "",
  });
  const [, pieces] = FORMS["content.repurposed@1"] ?? [];
  // Each format fits once.
  expect(blankItem(pieces as Items, [{ format: "x_thread" }], {}).format).toBe("linkedin_post");
});

it("calls a place what its form calls it", () => {
  expect(placeLabel("content.ads@1", "variants.2.primary_text")).toBe("Ad 3, primary text");
  expect(placeLabel("strategy.plan@1", "channels.1.kpis.0")).toBe("Channel 2, KPI 1");
  expect(placeLabel("strategy.plan@1", "kpis")).toBe("KPIs");
  expect(placeLabel("creative.visual_concepts@1", "concepts.0.palette")).toBe("Concept 1, colours");
  expect(placeLabel("content.social@1", "posts.0.hashtags.3")).toBe("Post 1, hashtags");
  expect(placeLabel("content.landing_page@1", "proof.0")).toBe("Proof point 1");
  expect(placeLabel("content.social@1", "posts.0.week")).toBe("Post 1, week");
  expect(placeLabel("plugin.note@1", "notes.0.text")).toBe("Note 1, text");
});
