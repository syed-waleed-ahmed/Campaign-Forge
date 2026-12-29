import { expect, it } from "vitest";
import { lineProblems, withValue, withoutEmptyLines, writable } from "./result";

it("shows the fields that a person writes", () => {
  const plan = { goals: ["a"], ice: 7, budget_amount: 5, week: null, objections: [], basis: "derived", weeks: 3 };
  expect(writable(plan)).toEqual(["goals", "weeks"]);
});

it("changes one value in a copy", () => {
  const before = { phases: [{ name: "One" }, { name: "Two" }], kpis: ["a", "b"] };
  const after = withValue(before, ["phases", 1, "name"], "Second");
  expect(after).toEqual({ phases: [{ name: "One" }, { name: "Second" }], kpis: ["a", "b"] });
  expect(before.phases[1]?.name).toBe("Two");
});

it("leaves out empty lines but no empty fields", () => {
  expect(withoutEmptyLines({ kpis: ["a", " ", ""], phases: [{ focus: "", weeks: 2 }] })).toEqual({
    kpis: ["a"],
    phases: [{ focus: "", weeks: 2 }],
  });
});

it("finds the line that the server refuses", () => {
  const problems = { "kpis.1": "Too long", "kpis.12": "Empty", kpisX: "Other" };
  expect(lineProblems(problems, "kpis")).toBe("Line 2: Too long. Line 13: Empty");
  expect(lineProblems({ kpis: "Too few" }, "kpis")).toBe("Too few");
  expect(lineProblems(problems, "goals")).toBeUndefined();
});
