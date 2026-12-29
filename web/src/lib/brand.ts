/** A brand profile as a form: every list is a text with one entry on each line. */
import {
  BRAND_LISTS,
  BRAND_TEXTS,
  type BrandCheck,
  type BrandProfile,
  DISCLAIMER_LIMIT,
  type PublishedText,
} from "../api/brands";
import { count, fieldLabel, list } from "./text";

export type TextName = keyof typeof BRAND_TEXTS;
export type ListName = keyof typeof BRAND_LISTS;
export type BrandForm = Record<TextName | ListName, string> & {
  disclaimers: { text: string; required_in: PublishedText[] }[];
};
export type Problems = Partial<Record<TextName | ListName, string>>;

const TEXTS = Object.keys(BRAND_TEXTS) as TextName[];
const LISTS = Object.keys(BRAND_LISTS) as ListName[];

export function brandForm(profile: Partial<BrandProfile>): BrandForm {
  return {
    ...Object.fromEntries(TEXTS.map((name) => [name, profile[name] ?? ""])),
    ...Object.fromEntries(LISTS.map((name) => [name, (profile[name] ?? []).join("\n")])),
    disclaimers: (profile.disclaimers ?? []).map(({ text, required_in = [] }) => ({
      text,
      required_in,
    })),
  } as BrandForm;
}

export function lines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
}

/** The profile to save. A sentence that is still empty is left out. */
export function brandProfile(form: BrandForm): BrandProfile {
  return {
    ...Object.fromEntries(TEXTS.map((name) => [name, form[name].trim()])),
    ...Object.fromEntries(LISTS.map((name) => [name, lines(form[name])])),
    disclaimers: form.disclaimers
      .map((entry) => ({ ...entry, text: entry.text.trim() }))
      .filter((entry) => entry.text),
  } as BrandProfile;
}

/** What the server would refuse. */
export function brandProblems(form: BrandForm): Problems {
  const problems: Problems = {};
  if (!form.name.trim()) problems.name = "The brand needs a name";
  if (!form.voice.trim()) problems.voice = "Describe how the brand sounds";
  for (const name of TEXTS) {
    const over = form[name].trim().length - BRAND_TEXTS[name];
    if (over > 0) problems[name] = `${count(over, "character")} over the limit`;
  }
  for (const name of LISTS) {
    const { entries, length } = BRAND_LISTS[name];
    const found = lines(form[name]);
    const long = found.find((line) => line.length > length);
    if (found.length > entries) problems[name] = `${found.length} lines, ${entries} fit`;
    else if (long) problems[name] = `"${long.slice(0, 30)}..." is over ${length} characters`;
  }
  const preferred = new Set(lines(form.preferred_terms).map((term) => term.toLowerCase()));
  const both = lines(form.banned_terms).find((term) => preferred.has(term.toLowerCase()));
  if (both) problems.banned_terms ??= `"${both}" is also in the list of words to use`;
  return problems;
}

export function fitsBrand(form: BrandForm): boolean {
  return (
    Object.keys(brandProblems(form)).length === 0 &&
    form.disclaimers.every(({ text }) => text.trim().length <= DISCLAIMER_LIMIT)
  );
}

/** The rules that code or the last verdict of the model calls broken. */
export function brokenRules({ rules, verdict }: BrandCheck): number {
  return (
    rules.filter((rule) => rule.status === "broken").length +
    (verdict?.rules.filter((rule) => rule.kept === false).length ?? 0)
  );
}

/** The places of a broken rule, text by text: `emails.0` and `emails.2` are "email 1 and email 3". */
export function placesByText(
  places: BrandCheck["rules"][number]["places"],
): { id: string; title: string; fields: string }[] {
  const texts = new Map<string, { title: string; fields: Set<string> }>();
  for (const { content_id, title, path } of places) {
    const text = texts.get(content_id) ?? { title, fields: new Set<string>() };
    if (path) text.fields.add(fieldLabel(path).toLowerCase());
    texts.set(content_id, text);
  }
  return [...texts].map(([id, { title, fields }]) => ({
    id,
    title,
    fields: list([...fields]),
  }));
}
