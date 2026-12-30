import type { CalendarEntry } from "../api/results";

const DAY_MS = 86_400_000;

export interface CalendarDay {
  /** The day of the campaign. Below 1 it is a day before its start. */
  day: number;
  /** Null as long as the campaign has no first day. */
  date: string | null;
  entries: CalendarEntry[];
}

/** The day `days` later. A date has no time and no zone here. */
export function later(date: string, days: number): string {
  return new Date(Date.parse(date) + days * DAY_MS).toISOString().slice(0, 10);
}

/**
 * The weeks from the first day of the campaign to its last entry, each with seven days. With a
 * first day a week begins on Monday, without one it begins with day 1, 8 and so on.
 */
export function weeksOf(start: string | null, entries: CalendarEntry[]): CalendarDay[][] {
  const before = start === null ? 0 : (new Date(Date.parse(start)).getUTCDay() + 6) % 7;
  const last = Math.max(1, ...entries.map((entry) => entry.day));
  return Array.from({ length: Math.ceil((last + before) / 7) }, (_, week) =>
    Array.from({ length: 7 }, (_, weekday) => {
      const day = week * 7 + weekday + 1 - before;
      return {
        day,
        date: start === null ? null : later(start, day - 1),
        entries: entries.filter((entry) => entry.day === day),
      };
    }),
  );
}
