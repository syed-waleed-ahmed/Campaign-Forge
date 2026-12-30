/** A type of campaign that a model suggests for a brief. */
import { type BriefDraft, request } from "./client";
import type { components } from "./schema";

export type TypeSuggestion = components["schemas"]["TypeSuggestionInfo"];

const PATH = "/campaign-types/suggestions";
const POLL_MS = 1000;

/** Asks a model, and waits for its answer. */
export async function suggestType(brief: BriefDraft): Promise<TypeSuggestion> {
  let suggestion = await request<TypeSuggestion>("POST", PATH, { body: { brief } });
  while (suggestion.running) {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    suggestion = await request<TypeSuggestion>("GET", `${PATH}/${suggestion.id}`);
  }
  return suggestion;
}
