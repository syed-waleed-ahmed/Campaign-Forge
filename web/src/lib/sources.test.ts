import { expect, it } from "vitest";
import { localDay, limitText, namesIn, usualDays } from "./sources";

const NOW = new Date(2026, 11, 30, 0, 30);

it("asks for the days since the start of the campaign, up to yesterday", () => {
  expect(localDay(NOW)).toBe("2026-12-30");
  expect(usualDays("2026-12-01", "2026-11-20T10:00:00Z", NOW)).toEqual({
    first: "2026-12-01",
    last: "2026-12-29",
  });
  // Without a start, the campaign has none of its links before it was made.
  expect(usualDays(null, "2026-11-20T12:00:00Z", NOW).first).toBe("2026-11-20");
});

it("asks for days that a server takes, whenever the campaign starts", () => {
  expect(usualDays("2027-02-01", "2026-11-20T10:00:00Z", NOW)).toEqual({
    first: "2026-12-29",
    last: "2026-12-29",
  });
  // Two years, both ends counted: the server takes 731 days.
  const { first } = usualDays("2019-01-01", "2019-01-01T10:00:00Z", NOW);
  expect((Date.parse("2026-12-29") - Date.parse(first)) / 86_400_000).toBe(730);
});

it("reads names with commas between them", () => {
  expect(namesIn(" summer-sale, winter ,,summer-sale")).toEqual(["summer-sale", "winter"]);
  expect(namesIn(" , ")).toEqual([]);
  // A server refuses a name of which nothing is left in a link.
  expect(namesIn("Летняя, ???, 2025")).toEqual(["Летняя", "2025"]);
});

it("says what limits the numbers, with the share and the day if they are known", () => {
  expect(limitText({ kind: "sampled", share: 0.25 })).toBe(
    "They are an estimate from 25% of the data.",
  );
  expect(limitText({ kind: "sampled", share: null })).toMatch(/from a part of the data/);
  expect(limitText({ kind: "unfinished", day: "2026-12-28" })).toMatch(/28.* was not final yet/);
  expect(limitText({ kind: "cut", day: "2026-12-05" })).toMatch(/before .*5.* was cut off/);
  expect(limitText({ kind: "withheld" })).toMatch(/too low/);
  expect(limitText({ kind: "other_row" })).toMatch(/missing/);
});
