import { useQuery } from "@tanstack/react-query";
import { request } from "./client";
import type { Results } from "./results";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Counted = Schemas["CountedInfo"];
export type Limit = Schemas["Limit"];
export type LeftOut = Schemas["LeftOutInfo"];
export type NotCounted = Schemas["NotCountedInfo"];
export type Source = Schemas["ResultSourceInfo"];
export type VisitsPreview = Schemas["VisitsPreviewInfo"];
export type TotalsPreview = Schemas["TotalsPreviewInfo"];
export type SourcePreview = VisitsPreview | TotalsPreview;

/** What a service that counts visits is asked for. Without a name in links, the server takes those
 * it knows. Any other needs nothing, because the server knows what it sent there. */
export interface Question {
  first_day?: string;
  last_day?: string;
  link_names?: string[];
}

const path = (campaign: string, source: string) =>
  `/campaigns/${campaign}/results/sources/${source}`;

export const sourcesApi = {
  preview: (campaign: string, source: string, question: Question) =>
    request<SourcePreview>("POST", `${path(campaign, source)}/preview`, { body: question }),
  save: (campaign: string, source: string, question: Question, fingerprint: string) =>
    request<Results>("POST", `${path(campaign, source)}/imports`, {
      body: { ...question, fingerprint },
    }),
};

/** The services that this server can ask for results. */
export function useSources() {
  return useQuery({
    queryKey: ["result-sources"],
    queryFn: () => request<Source[]>("GET", "/results/sources"),
  });
}
