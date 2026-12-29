/** Approving texts, and taking a campaign live. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type Content, request } from "./client";
import { useRefresh } from "./facts";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type LaunchCheck = Schemas["LaunchInfo"];
export type LaunchRule = Schemas["LaunchRuleInfo"];
export type CampaignStatus = Schemas["CampaignStatus"];
export type StatusChange = Schemas["StatusRequest"];

const approval = (campaign: string, item: string) =>
  `/campaigns/${campaign}/content/${item}/approval`;
const key = (campaign: string) => [...keys.campaign(campaign), "launch"];

export const launchApi = {
  approve: (campaign: string, item: string, version: number) =>
    request<Content>("POST", approval(campaign, item), { body: { version } }),
  withdraw: (campaign: string, item: string, version: number) =>
    request<Content>("DELETE", `${approval(campaign, item)}?version=${version}`),
  check: (campaign: string) => request<LaunchCheck>("GET", `/campaigns/${campaign}/launch`),
  change: (campaign: string, body: StatusChange) =>
    request<LaunchCheck>("POST", `/campaigns/${campaign}/status`, { body }),
};

export function useLaunchCheck(campaign: string) {
  return useQuery({
    queryKey: key(campaign),
    queryFn: () => launchApi.check(campaign),
    // A run is still writing the texts that it checks.
    refetchInterval: (query) => (query.state.data?.digest && query.state.data.blocked ? 3000 : false),
  });
}

export function useStoreLaunchCheck(campaign: string) {
  const client = useQueryClient();
  const refresh = useRefresh(campaign);
  return (check: LaunchCheck) => {
    client.setQueryData(key(campaign), check);
    refresh();
  };
}
