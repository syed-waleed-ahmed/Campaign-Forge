import { expect, it } from "vitest";
import { at, besideOf, followed, moved, placesOf, put, ruleOf, same } from "./places";

const DATA = {
  name: "A",
  emails: [
    { subject: "One", tags: ["a", "b"] },
    { subject: "Two", tags: [] },
  ],
};

it("leads from a place to its rule, and to another field of the same item", () => {
  expect(ruleOf("emails.10.subject")).toBe("emails[].subject");
  expect(ruleOf("emails.1.tags.0")).toBe("emails[].tags[]");
  expect(ruleOf("emails.1")).toBe("emails[]");
  expect(besideOf("emails.1.tags.4", "emails[].subject")).toBe("emails.1.subject");
});

it("finds every place that a rule is about", () => {
  expect(placesOf(DATA, "name")).toEqual(["name"]);
  expect(placesOf(DATA, "emails[].subject")).toEqual(["emails.0.subject", "emails.1.subject"]);
  expect(placesOf(DATA, "emails[].tags[]")).toEqual(["emails.0.tags.0", "emails.0.tags.1"]);
  expect(placesOf({}, "emails[].tags[]")).toEqual([]);
});

it("changes one place and leaves everything else as it is", () => {
  const next = put(DATA, "emails.1.subject", "New");
  expect(at(next, "emails.1")).toEqual({ subject: "New", tags: [] });
  expect(at(next, "emails.0")).toBe(DATA.emails[0]);
  expect(DATA.emails[1]?.subject).toBe("Two");
  expect(at(DATA, "emails.5.subject")).toBeUndefined();
});

it("moves an item up and down", () => {
  expect(moved(["a", "b", "c"], 0, 2)).toEqual(["b", "c", "a"]);
  expect(moved(["a", "b", "c"], 2, 1)).toEqual(["a", "c", "b"]);
});

it("finds an item again after the server has sorted the list", () => {
  const [one, two] = DATA.emails;
  expect(followed(two, [two, one], 1)).toBe(0);
  // It came back with a space less and with a value from code.
  expect(followed({ day: 1, body: "x " }, [{ day: 1, body: "x", week: 1 }, { day: 9 }], 1)).toBe(0);
  // Two that are the same: it stays where it is.
  expect(followed(one, [one, one], 1)).toBe(1);
});

it("does not take a space at the end for a change of a text", () => {
  expect(same("a ", "a")).toBe(true);
  expect(same(["a"], ["a"])).toBe(true);
  expect(same("a", "b")).toBe(false);
});
