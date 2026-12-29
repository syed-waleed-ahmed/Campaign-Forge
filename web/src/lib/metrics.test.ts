import { expect, it } from "vitest";
import { daysBetween, daysText, metricText, share } from "./metrics";

it("writes each number in its own unit", () => {
  expect(metricText("impressions", 1234567)).toBe("1,234,567");
  expect(metricText("conversions", 2.5)).toBe("2.5");
  expect(metricText("ctr", 0.0244)).toBe("2.44%");
  expect(metricText("spend", 45)).toBe("45.00");
  // Less than a cent is not free.
  expect(metricText("cpc", 0.0042)).toBe("0.0042");
  expect(metricText("cpc", 0)).toBe("0.00");
  expect(share(0.2)).toBe("20%");
});

it("counts days over a change of the year and of the clocks", () => {
  expect(daysBetween("2026-12-31", "2027-01-01")).toBe(1);
  expect(daysBetween("2027-03-27", "2027-03-29")).toBe(2);
  expect(daysText("2026-12-31", "2026-12-31")).not.toContain(" to ");
});
