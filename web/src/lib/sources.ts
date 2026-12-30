import type { Import } from "../api/results";
import type { Limit, NotCounted, Source } from "../api/resultSources";
import { later } from "./calendar";
import { dayText, share } from "./metrics";
import { words } from "./text";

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

/** What was sent to a service that takes texts. */
export const partOf = (source: Source["id"]) => (source === "brevo" ? "email" : "post");

/** Buffer and Brevo give the total of a post or an email. Every other number is of one day. */
export const isTotal = (source: Import["source"]) => source === "buffer" || source === "brevo";

/** What a service can say, before it is asked. */
export function aboutText({ id, name, counts }: Source): string {
  const what =
    counts === "visits"
      ? "How many visits the links of your texts brought, and how many key events followed."
      : `The ${id === "brevo" ? "clicks in each email" : "impressions and clicks of each post"} that this campaign sent to ${name}, as a total since it went out.`;
  return `${what} You see the numbers before anything is saved.`;
}

const PLANNED = () => "Planned, and not out yet";
const LEAVING = () => "Going out right now";
const CANCELLED = (name: string) => `Cancelled in ${name}`;
/** What Buffer and Brevo call something that is not out. */
const STATES = new Map<string, (name: string) => string>([
  ["draft", (name) => `Still a draft in ${name}`],
  ["needs_approval", (name) => `Waiting for an approval in ${name}`],
  ["scheduled", PLANNED],
  ["queued", PLANNED],
  ["sending", LEAVING],
  ["in_process", LEAVING],
  ["in_review", (name) => `${name} checks it before it goes out`],
  ["suspended", (name) => `Stopped in ${name}`],
  ["cancelling", CANCELLED],
  ["cancelled", CANCELLED],
  ["error", (name) => `${name} could not publish it`],
]);

/** Why a post or an email has no number. */
export function whyText({ reason, state }: Pick<NotCounted, "reason" | "state">, name: string): string {
  switch (reason) {
    case "not_out":
      return STATES.get(state)?.(name) ?? `Not out, because ${name} calls it "${words(state)}"`;
    case "no_date":
      return state === "archive"
        ? `In the archive of ${name}, which does not say when it went out`
        : `${name} does not say when it went out`;
    case "reminder":
      return `${name} reminded somebody to publish it, and does not know if that was done`;
    case "not_counted":
      return `Out, but ${name} has not counted anything yet`;
    case "no_numbers":
      return `Out, but ${name} has no impressions or clicks above 0 for it`;
    case "gone":
      return `Not in ${name} any more`;
    case "hidden":
      return `${name} does not show it to the key of this server`;
    case "account_gone":
      return `Its account is not in ${name} any more`;
    case "unknown":
      return `It may be in ${name}, but no answer said so when it was sent`;
  }
}
