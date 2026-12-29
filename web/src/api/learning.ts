import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BRANDS, FOLLOW_BRANDS } from "./brands";
import { request } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Learning = Schemas["LearningInfo"];
export type Writing = Schemas["WritingInfo"];
export type CriticRecord = Schemas["CriticInfo"];
export type Suggestions = Schemas["SuggestionList"];
export type Suggestion = Schemas["SuggestionInfo"];
export type Decision = Schemas["SuggestionAnswer"]["decision"];

export function useLearning() {
  return useQuery({
    queryKey: ["learning"],
    queryFn: () => request<Learning>("GET", "/learning"),
    // It reads many texts, and one more approval hardly changes it.
    staleTime: 60_000,
  });
}

const pathOf = (brand: string) => `/brands/${encodeURIComponent(brand)}/suggestions`;
const suggestionsKey = (brand: string) => ["suggestions", brand];

export function useSuggestions(brand: string) {
  return useQuery({
    queryKey: suggestionsKey(brand),
    queryFn: () => request<Suggestions>("GET", pathOf(brand)),
  });
}

export function useAnswer(brand: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (answer: { term: string; decision: Decision }) =>
      request<Suggestions>("POST", pathOf(brand), { body: answer }),
    onSuccess: (left, { decision }) => {
      client.setQueryData(suggestionsKey(brand), left);
      if (decision === "reject") return;
      for (const queryKey of [BRANDS, ...FOLLOW_BRANDS]) {
        void client.invalidateQueries({ queryKey });
      }
    },
    // Somebody else has answered it, or the texts changed.
    onError: () => void client.invalidateQueries({ queryKey: suggestionsKey(brand) }),
  });
}
