import type { Limits } from "../api/client";
import { type Data, at, besideOf, listAt, placesOf, ruleOf, textAt } from "./places";
import { count } from "./text";

type Rule = Limits["fields"][string];
type Case = Limits["cases"][number];

/** What fits into one field right now. */
export interface Room extends Pick<Rule, "max" | "recommended"> {
  /** `paragraph`: the length is that of each part between blank lines. */
  per: "text" | "paragraph";
  /** The length depends on another field, such as the platform, so it is always worth a look. */
  depends: boolean;
}

/** Problems by the place of their field, such as `emails.0.subject`. */
export type Problems = Record<string, string>;

/** Not an error while someone is still filling in the form. */
export const BLANK = "This cannot be empty";

/** The server counts an emoji as one character, and so does this. */
export function lengthOf(text: string): number {
  // Only a text with characters of two units needs to be taken apart.
  return /[\ud800-\udfff]/.test(text) ? Array.from(text).length : text.length;
}

/** How much room a text takes in a request to a model: its bytes in UTF-8, as the server counts. */
export function bytesOf(text: string): number {
  return new TextEncoder().encode(text).length;
}

/** The part of a text that people see, and what is cut off behind it. */
export function cutAt(text: string, length: number | null): [shown: string, rest: string] {
  if (length === null || lengthOf(text) <= length) return [text, ""];
  const characters = Array.from(text);
  return [characters.slice(0, length).join(""), characters.slice(length).join("")];
}

/** The parts between blank lines, as the server separates them. */
export function paragraphs(text: string): string[] {
  return text
    .split("\n\n")
    .map((part) => part.trim())
    .filter(Boolean);
}

/** The case of the server that holds for the item at `place`, such as the platform of an ad. */
export function caseOf(limits: Limits, data: Data, place: string): Case | undefined {
  return limits.cases.find((candidate) => {
    const value = textAt(data, besideOf(place, candidate.field)).trim().toLowerCase();
    return (
      candidate.equals.includes(value) || candidate.contains.some((part) => value.includes(part))
    );
  });
}

export function roomAt(limits: Limits, data: Data, place: string): Room {
  const rule = limits.fields[ruleOf(place)];
  const special = caseOf(limits, data, place)?.limits[ruleOf(place)];
  return {
    max: special?.max ?? rule?.max ?? null,
    recommended: special?.recommended ?? rule?.recommended ?? null,
    per: special?.per ?? "text",
    depends: special !== undefined,
  };
}

/** The length that `room` is about: of the whole text, or of its longest paragraph. */
export function measured(text: string, { per }: Pick<Room, "per">): number {
  return per === "text" ? lengthOf(text) : Math.max(0, ...paragraphs(text).map(lengthOf));
}

/**
 * What the server would refuse, found while typing. The server checks everything again and has
 * the last word.
 */
export function findProblems(data: Data, limits: Limits): Problems {
  const problems: Problems = {};
  for (const [path, rule] of Object.entries(limits.fields)) {
    for (const place of placesOf(data, path)) {
      const problem = problemOf(at(data, place), rule, () => roomAt(limits, data, place));
      if (problem) problems[place] = problem;
    }
  }
  return problems;
}

function problemOf(value: unknown, rule: Rule, room: () => Room): string | undefined {
  if (rule.type === "text") {
    const text = typeof value === "string" ? value : "";
    if ((rule.required || rule.pattern) && !text.trim()) return BLANK;
    if (rule.pattern && !new RegExp(rule.pattern).test(text)) return "Write it like the example";
    return overLimit(text, room());
  }
  const number = rule.type === "list" ? listAt({ value }, "value").length : Number(value);
  const low = rule.min !== null && number < rule.min;
  const high = rule.max !== null && number > rule.max;
  if (rule.type === "list") {
    if (low && number === 0 && rule.min === 1) return BLANK;
    if (low) return `At least ${rule.min} ${rule.min === 1 ? "is" : "are"} needed`;
    return high ? `${rule.max} at most, and there are ${number}` : undefined;
  }
  if (typeof value === "number" && Number.isInteger(value) && !low && !high) return undefined;
  return rule.max === null
    ? `A whole number from ${rule.min ?? 0}`
    : `A whole number from ${rule.min ?? 0} to ${rule.max}`;
}

export function overLimit(text: string, room: Pick<Room, "max" | "per">): string | undefined {
  const over = room.max === null ? 0 : measured(text, room) - room.max;
  if (over <= 0) return undefined;
  const where = room.per === "paragraph" ? " in one post" : "";
  return `${count(over, "character")} over the limit of ${room.max}${where}`;
}

/** The server's list of problems ("emails.0.subject: too long") by place. */
export function readProblems(details: string[]): Problems {
  return Object.fromEntries(
    details.map((detail) => {
      const [, place = "", problem = detail] = /^([\w.[\]]+|the whole text): (.*)$/s.exec(detail) ?? [];
      return [place.includes(" ") ? "" : place, problem];
    }),
  );
}
