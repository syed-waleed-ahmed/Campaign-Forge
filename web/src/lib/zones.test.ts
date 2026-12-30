import { expect, it } from "vitest";
import { clockIn, firstTime, instantOf, knownZone } from "./zones";

it.each([
  ["2027-01-05", "09:00", "Europe/Rome", "2027-01-05T08:00:00.000Z"],
  ["2027-07-05", "09:00", "Europe/Rome", "2027-07-05T07:00:00.000Z"],
  ["2027-01-05", "00:30", "Pacific/Kiritimati", "2027-01-04T10:30:00.000Z"],
  ["2027-01-05", "23:30", "Pacific/Pago_Pago", "2027-01-06T10:30:00.000Z"],
  ["2027-01-05", "09:15", "Asia/Kathmandu", "2027-01-05T03:30:00.000Z"],
  // The days on which the clocks change, before and after that.
  ["2027-03-28", "01:30", "Europe/Rome", "2027-03-28T00:30:00.000Z"],
  ["2027-03-28", "09:00", "Europe/Rome", "2027-03-28T07:00:00.000Z"],
  ["2027-10-31", "09:00", "Europe/Rome", "2027-10-31T08:00:00.000Z"],
  ["2027-03-14", "00:30", "America/New_York", "2027-03-14T05:30:00.000Z"],
])("%s %s in %s is %s", (date, time, zone, instant) => {
  expect(instantOf(date, time, zone).toISOString()).toBe(instant);
  expect(clockIn(zone, new Date(instant))).toEqual({ date, time });
});

it("reads the clock at midnight", () => {
  const midnight = new Date("2027-01-04T23:00:00Z");
  expect(clockIn("Europe/Rome", midnight)).toEqual({ date: "2027-01-05", time: "00:00" });
});

it("falls back to the zone of the browser", () => {
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  expect(knownZone("Europe/Rome")).toBe("Europe/Rome");
  expect(knownZone(null)).toBe(here);
  expect(knownZone("Moon/Tranquility")).toBe(here);
});

it.each([
  ["2027-01-04T10:00:00Z", "09:00"], // the day before
  ["2027-01-05T07:00:00Z", "09:00"], // 8:00 there
  ["2027-01-05T07:50:00Z", "09:30"], // 8:50 there
  ["2027-01-05T14:20:00Z", "16:00"], // 15:20 there
  ["2027-01-05T22:50:00Z", null], // 23:50 there
  ["2027-01-06T10:00:00Z", null], // the day after
])("at %s a post can begin at %s", (now, time) => {
  expect(firstTime("2027-01-05", "Europe/Rome", new Date(now))).toBe(time);
});
