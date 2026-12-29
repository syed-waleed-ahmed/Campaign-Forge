import { describe, expect, it } from "vitest";
import type { BriefDraft } from "../api/client";
import { entries, hasOptions, listProblem, numberProblem, optionsFit, wholeNumber } from "./brief";

const BRIEF: BriefDraft = {
  product_name: "",
  product_description: "",
  target_audience: "",
  goal: "",
  tone: "",
  channels: [],
  objective: null,
  budget: null,
  duration_weeks: null,
  key_messages: [],
  exclusions: [],
  language: null,
};

describe("a whole number", () => {
  it.each([
    ["5000", 5000],
    ["5,000", 5000],
    ["5.000", 5000],
    ["1 250 000", 1250000],
    [" 12 ", 12],
    ["", null],
    ["  ", null],
  ])("reads %j as %j", (text, number) => {
    expect(wholeNumber(text)).toBe(number);
  });

  it.each(["5.5", "49,90", "-3", "5k", "about 500", "1.00", "5000 EUR"])("refuses %j", (text) => {
    expect(wholeNumber(text)).toBeNaN();
    expect(numberProblem(wholeNumber(text), 52)).toBe("Write a whole number, such as 12 or 5000");
  });

  it("has a range", () => {
    expect(numberProblem(null, 52)).toBeUndefined();
    expect(numberProblem(52, 52)).toBeUndefined();
    expect(numberProblem(0, 52)).toBe("From 1 to 52");
    expect(numberProblem(5001, 5000)).toBe("From 1 to 5,000");
  });
});

it("takes one entry per line", () => {
  expect(entries("Free returns\n\n  Made in Turin \n")).toEqual(["Free returns", "Made in Turin"]);
  expect(listProblem(["a", "b"], 2)).toBeUndefined();
  expect(listProblem(["a", "b", "c"], 2)).toBe("3 entries, 2 fit");
  expect(listProblem(["a", "b".repeat(230)], 2)).toBe("Entry 2 has 230 characters, 200 fit");
});

it("knows whether an optional field is filled in, and whether the server takes it", () => {
  expect(hasOptions(BRIEF)).toBe(false);
  expect(optionsFit(BRIEF)).toBe(true);
  const budget = { amount: NaN, currency: "EUR" } as const;
  expect(hasOptions({ ...BRIEF, budget })).toBe(true);
  expect(optionsFit({ ...BRIEF, budget })).toBe(false);
  expect(optionsFit({ ...BRIEF, exclusions: ["cheap"], duration_weeks: 6 })).toBe(true);
});
