/** The result of a step as a form: which of its fields a person can write, and how. */

export type Json = string | number | boolean | null | Json[] | { [name: string]: Json };
export type Fields = Record<string, Json>;

/** What code computes or an agent cites. The server sets or checks it again. */
const NOT_WRITTEN = new Set([
  "basis",
  "evidence_ids",
  "warnings",
  "left_out",
  "share_percent",
  "budget",
  "budget_amount",
  "ice",
  "word_count",
  "passed",
  "score",
]);

export function isFields(value: Json | undefined): value is Fields {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The fields to show. An empty value does not say what belongs there, so it is left out. */
export function writable(value: Fields): string[] {
  return Object.keys(value).filter((name) => {
    const field = value[name];
    return !NOT_WRITTEN.has(name) && field != null && !(Array.isArray(field) && !field.length);
  });
}

/** Whether a list can be written with one entry per line. */
export function isLines(value: Json[]): value is string[] {
  return value.every((entry) => typeof entry === "string" && !entry.includes("\n"));
}

/** A copy of `value` with `entry` at `path`. */
export function withValue(value: Json, path: readonly (string | number)[], entry: Json): Json {
  const [first, ...rest] = path;
  if (first === undefined) return entry;
  if (Array.isArray(value)) {
    return value.map((old, index) => (index === first ? withValue(old, rest, entry) : old));
  }
  if (!isFields(value)) return value;
  return { ...value, [first]: withValue(value[first] ?? null, rest, entry) };
}

/** Without the empty lines that are left while someone writes a list. */
export function withoutEmptyLines(value: Json): Json {
  if (Array.isArray(value)) {
    return value.filter((entry) => typeof entry !== "string" || entry.trim()).map(withoutEmptyLines);
  }
  if (!isFields(value)) return value;
  return Object.fromEntries(
    Object.entries(value).map(([name, entry]) => [name, withoutEmptyLines(entry)]),
  );
}

/** What the server says about a list that is written in one field, by its lines. */
export function lineProblems(problems: Record<string, string>, place: string): string | undefined {
  const found = Object.entries(problems)
    .filter(([other]) => other === place || other.startsWith(`${place}.`))
    .map(([other, problem]) => {
      const line = other.slice(place.length + 1);
      return /^\d+$/.test(line) ? `Line ${Number(line) + 1}: ${problem}` : problem;
    });
  return found.length > 0 ? found.join(". ") : undefined;
}
