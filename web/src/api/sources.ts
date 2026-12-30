/** The sources of a campaign: texts that its research reads as evidence. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type Campaign, isConflict, isGone, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Sources = Schemas["SourcesInfo"];
export type Source = Schemas["CampaignSourceInfo"];
export type SourceValues = Required<Schemas["SourceCreate"]>;

const path = (campaign: string) => `/campaigns/${campaign}/sources`;
// Who reads them, and how much, depends on the type of the campaign.
const key = ({ id, workflow }: Campaign) => [...keys.campaign(id), "sources", workflow];

export const sourcesApi = {
  read: (campaign: string) => request<Sources>("GET", path(campaign)),
  add: (campaign: string, body: SourceValues) =>
    request<Sources>("POST", path(campaign), { body }),
  update: (campaign: string, id: string, body: SourceValues & { revision: number }) =>
    request<Sources>("PUT", `${path(campaign)}/${id}`, { body }),
  remove: (campaign: string, source: Source) =>
    request<Sources>("DELETE", `${path(campaign)}/${source.id}?revision=${source.revision}`),
};

export function useSources(campaign: Campaign) {
  return useQuery({
    queryKey: key(campaign),
    queryFn: () => sourcesApi.read(campaign.id),
    placeholderData: keepPreviousData,
  });
}

/**
 * Whatever changes the campaign on the page of its brief takes turns: each change raises the
 * revision that the next one has to name.
 */
export const TURNS = { id: "campaign-changes" };

/** `follow` gets the revision of the campaign after the change, before the next one has its turn. */
export function useChangeSources<T>(
  campaign: Campaign,
  follow: (revision: number) => void,
  send: (input: T) => Promise<Sources>,
) {
  const client = useQueryClient();
  // The notes on the texts, the plan and the list of campaigns depend on the sources.
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["content", campaign.id] });
    void client.invalidateQueries({ queryKey: keys.campaigns });
    // Waited for, so that its answer cannot replace that of the next change with an older one.
    return client.invalidateQueries({ queryKey: keys.campaign(campaign.id) });
  };
  return useMutation({
    scope: TURNS,
    mutationFn: async (input: T) => {
      const sources = await send(input);
      follow(sources.campaign_revision);
      client.setQueryData(key(campaign), sources);
      return sources;
    },
    onSuccess: refresh,
    onError: (error) => (isConflict(error) || isGone(error) ? refresh() : undefined),
  });
}
