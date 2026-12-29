import { expect, it } from "vitest";
import { groupParts, valueAt } from "./parts";

const DATA = {
  name: "Launch",
  emails: [
    { subject: "Hello", body: "Text" },
    { subject: "", body: "Only a body" },
  ],
  headlines: ["One line\nand another"],
  variants: [{ platform: "google ads", headline: "A headline that is a good deal longer than it" }],
};

it("puts the fields of an item below the item", () => {
  const paths = ["name", "emails.0", "emails.0.subject", "emails.0.body", "emails.1", "headlines.0"];
  expect(groupParts(paths, DATA)).toEqual([
    { path: "name", start: "Launch", fields: [] },
    { path: "emails.0", start: "Hello", fields: ["emails.0.subject", "emails.0.body"] },
    { path: "emails.1", start: "", fields: [] },
    { path: "headlines.0", start: "One line and another", fields: [] },
  ]);
});

it("does not take part 10 for a field of part 1", () => {
  const data = { headlines: Array.from({ length: 11 }, (_, index) => `Line ${index}`) };
  const parts = groupParts(["headlines.1", "headlines.10"], data);
  expect(parts.map((part) => part.path)).toEqual(["headlines.1", "headlines.10"]);
});

it("names an ad by its platform and cuts a long name", () => {
  const [ad] = groupParts(["variants.0"], DATA);
  expect(ad?.start).toBe("google ads: A headline that is a good deal...");
});

it("finds a value by its place", () => {
  expect(valueAt(DATA, "emails.0.subject")).toBe("Hello");
  expect(valueAt(DATA, "")).toBe(DATA);
  expect(valueAt(DATA, "emails.7.subject")).toBeUndefined();
  expect(valueAt(DATA, "name.0.x")).toBeUndefined();
});
