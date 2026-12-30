import type { Limit } from "../api/resultSources";
import { later } from "./calendar";
import { dayText, share } from "./metrics";

/** A server takes no question about more days. */
const MOST_DAYS = 731;

/** The day of a moment as the reader's calendar has it: `2026-12-31`. */
export function localDay(moment: Date): string {
  const parts = [moment.getFullYear(), moment.getMonth() + 1, moment.getDate()];
  return parts.map((part) => String(part).padStart(2, "0")).join("-");
}

/** From the start of the campaign to yesterday, the last day that is over. */
export function usualDays(start: string | null | undefined, created: string, now = new Date()) {
  const last = later(localDay(now), -1);
  const first = start ?? localDay(new Date(created));
  const earliest = later(last, 1 - MOST_DAYS);
  return { first: first > last ? last : first < earliest ? earliest : first, last };
}

/** Names that a person typed, with commas between them. A link has only letters and digits of a
 * name, so without any it is none. */
export function namesIn(text: string): string[] {
  const names = text.split(",").map((name) => name.trim());
  return [...new Set(names)].filter((name) => /[\p{L}\p{N}]/u.test(name));
}

/** What limits the trust in the numbers of a service, in a sentence. */
export function limitText({ kind, share: part, day }: Limit): string {
  switch (kind) {
    case "sampled":
      return part == null
        ? "They are an estimate from a part of the data."
        : `They are an estimate from ${share(part)} of the data.`;
    case "withheld":
      return "Small numbers may be held back to protect visitors, so these can be too low.";
    case "other_row":
      return "Rare links were counted together in one row, so some visits can be missing here.";
    case "cut":
      return day == null
        ? "A part of the days was cut off."
        : `Everything from before ${dayText(day)} was cut off.`;
    case "unfinished":
      return day == null
        ? "They were not final yet. Get the results again later."
        : `What came in from ${dayText(day)} on was not final yet. Get the results again later.`;
  }
}
