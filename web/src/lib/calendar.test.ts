import { expect, it } from "vitest";
import type { CalendarEntry } from "../api/results";
import { weeksOf } from "./calendar";

const on = (day: number) => ({ day, tag: `on-${day}` }) as CalendarEntry;

it("begins a week on Monday, with the days before the campaign", () => {
  // 31 December 2026 is a Thursday.
  const weeks = weeksOf("2026-12-31", [on(1), on(5), on(5)]);
  expect(weeks).toHaveLength(2);
  expect(weeks[0]?.map(({ day }) => day)).toEqual([-2, -1, 0, 1, 2, 3, 4]);
  expect(weeks[0]?.map(({ date }) => date?.slice(5))).toEqual([
    "12-28",
    "12-29",
    "12-30",
    "12-31",
    "01-01",
    "01-02",
    "01-03",
  ]);
  expect(weeks[1]?.[0]).toEqual({ day: 5, date: "2027-01-04", entries: [on(5), on(5)] });
});

it.each([
  ["a Monday", "2026-12-07", 7, 1],
  ["a Monday, one day more", "2026-12-07", 8, 2],
  ["a Sunday", "2026-12-06", 1, 1],
  ["a Sunday, one day more", "2026-12-06", 2, 2],
  ["no first day", null, 7, 1],
  ["no first day, one day more", null, 8, 2],
])("ends with the week of the last entry: %s", (_, start, last, weeks) => {
  expect(weeksOf(start, [on(last)])).toHaveLength(weeks);
});

it("counts days as long as the campaign has no first day", () => {
  const [week] = weeksOf(null, [on(3)]);
  expect(week?.map(({ day }) => day)).toEqual([1, 2, 3, 4, 5, 6, 7]);
  expect(week?.every(({ date }) => date === null)).toBe(true);
});

it("keeps every day once where the clocks change", () => {
  const dates = weeksOf("2026-10-19", [on(14)]).flat();
  expect(new Set(dates.map(({ date }) => date)).size).toBe(14);
  expect(dates[13]?.date).toBe("2026-11-01");
});
