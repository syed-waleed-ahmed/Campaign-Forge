/** An audience as a form: the criteria are a text with one entry on each line. */
import { AUDIENCE_LIMITS, type AudienceProfile, type AudienceText, type Persona } from "../api/audiences";
import { lines } from "./brand";
import { count } from "./text";

export interface AudienceForm {
  name: string;
  description: string;
  criteria: string;
  personas: Persona[];
}
export type AudienceProblems = Partial<Record<"name" | "description" | "criteria", string>>;

export function audienceForm(profile: Partial<AudienceProfile>): AudienceForm {
  return {
    name: profile.name ?? "",
    description: profile.description ?? "",
    criteria: (profile.criteria ?? []).join("\n"),
    personas: profile.personas ?? [],
  };
}

/** What to save. A persona that is still empty is left out; the server knows the authors. */
export function audienceText(form: AudienceForm): AudienceText {
  return {
    name: form.name.trim(),
    description: form.description.trim(),
    criteria: lines(form.criteria),
    personas: form.personas
      .map(({ name, description }) => ({ name: name.trim(), description: description.trim() }))
      .filter(({ name, description }) => name || description),
  };
}

/** How long it is in a brief. The server puts the parts together in the same way. */
export function briefLength(form: AudienceForm): number {
  const { description, criteria, personas } = audienceText(form);
  return [
    description,
    ...(criteria.length > 0 ? [`Criteria: ${criteria.join("; ")}.`] : []),
    ...personas.map((persona) => `${persona.name}: ${persona.description}`),
  ].join("\n").length;
}

/** What the server would refuse. A persona says for itself what is wrong with it. */
export function audienceProblems(form: AudienceForm): AudienceProblems {
  const problems: AudienceProblems = {};
  if (!form.name.trim()) problems.name = "The audience needs a name";
  const over = briefLength(form) - AUDIENCE_LIMITS.text;
  if (!form.description.trim()) problems.description = "Describe who they are";
  else if (over > 0) {
    problems.description = `All parts together are ${count(over, "character")} too long for a brief`;
  }
  const criteria = lines(form.criteria);
  const long = criteria.find((line) => line.length > AUDIENCE_LIMITS.criterion);
  if (criteria.length > AUDIENCE_LIMITS.criteria) {
    problems.criteria = `${criteria.length} lines, ${AUDIENCE_LIMITS.criteria} fit`;
  } else if (long) {
    problems.criteria = `"${long.slice(0, 30)}..." is over ${AUDIENCE_LIMITS.criterion} characters`;
  }
  return problems;
}

/** What is missing in a persona that was begun. */
export function personaProblems({ name, description }: Persona): { name?: string; description?: string } {
  if (!name.trim() === !description.trim()) return {};
  return name.trim() ? { description: "Say something about them" } : { name: "Give them a name" };
}

export function fitsAudience(form: AudienceForm): boolean {
  return (
    Object.keys(audienceProblems(form)).length === 0 &&
    form.name.trim().length <= AUDIENCE_LIMITS.name &&
    form.personas.every(
      (persona) =>
        Object.keys(personaProblems(persona)).length === 0 &&
        persona.name.trim().length <= AUDIENCE_LIMITS.personaName &&
        persona.description.trim().length <= AUDIENCE_LIMITS.persona,
    )
  );
}

/** How the audience in a brief relates to the saved one that it started from. */
export type AudienceState = "own" | "gone" | "same" | "edited" | "older";

export function audienceState(
  use: { id: string; revision: number } | null,
  text: string,
  saved: { id: string; revision: number; brief_text: string }[],
): AudienceState {
  if (!use) return "own";
  const now = saved.find((audience) => audience.id === use.id);
  if (!now) return "gone";
  if (text.trim() === now.brief_text) return "same";
  return use.revision < now.revision ? "older" : "edited";
}
