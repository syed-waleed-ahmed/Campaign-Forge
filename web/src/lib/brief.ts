import type { BriefDraft } from "../api/client";
import { OPTION_LIMITS } from "../api/limits";
import { count } from "./text";

/** The entries of a list that is written with one per line. */
export function entries(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/**
 * The number in a text such as "5000", "5,000" or "5 000"; `null` for an empty text and `NaN`
 * for anything else. A cent is no whole number.
 */
export function wholeNumber(text: string): number | null {
  const digits = text.trim().replace(/(\d)[\s.,'\u2019](?=\d{3}(?!\d))/g, "$1");
  if (!digits) return null;
  return /^\d+$/.test(digits) ? Number(digits) : NaN;
}

export function listProblem(items: string[], most: number): string | undefined {
  if (items.length > most) return `${count(items.length, "entry", "entries")}, ${most} fit`;
  // The server counts an emoji as one character.
  const lengths = items.map((item) => Array.from(item).length);
  const long = lengths.findIndex((length) => length > OPTION_LIMITS.entry);
  const length = lengths[long] ?? 0;
  return long < 0
    ? undefined
    : `Entry ${long + 1} has ${count(length, "character")}, ${OPTION_LIMITS.entry} fit`;
}

export function numberProblem(value: number | null, most: number): string | undefined {
  if (value === null) return undefined;
  if (Number.isNaN(value)) return "Write a whole number, such as 12 or 5000";
  return value < 1 || value > most ? `From 1 to ${most.toLocaleString("en")}` : undefined;
}

/** What is wrong with the optional fields, by field. The server would refuse them. */
export function optionProblems(brief: BriefDraft) {
  return {
    budget: numberProblem(brief.budget?.amount ?? null, OPTION_LIMITS.budget),
    duration_weeks: numberProblem(brief.duration_weeks, OPTION_LIMITS.duration_weeks),
    key_messages: listProblem(brief.key_messages, OPTION_LIMITS.key_messages),
    exclusions: listProblem(brief.exclusions, OPTION_LIMITS.exclusions),
  };
}

export function optionsFit(brief: BriefDraft): boolean {
  return Object.values(optionProblems(brief)).every((problem) => problem === undefined);
}

export function hasOptions(brief: BriefDraft): boolean {
  return (
    brief.key_messages.length > 0 ||
    brief.exclusions.length > 0 ||
    [brief.objective, brief.budget, brief.duration_weeks, brief.language].some(
      (value) => value !== null,
    )
  );
}
