/** The campaign table, what needs a person, and copying, archiving and deleting campaigns. */
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { type Campaign, type CampaignList, type CampaignSummary, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Attention = Schemas["AttentionInfo"];
export type Extent = Schemas["CampaignExtentInfo"];
export type CampaignStatus = CampaignSummary["status"];

export const SORTS = { updated: "Last change", name: "Name", created: "Start" } as const;
export type Sort = keyof typeof SORTS;

/** What the table shows. An empty string filters nothing. */
export interface TableQuery {
  search: string;
  status: CampaignStatus | "archived" | "";
  type: string;
  sort: Sort;
}

/** How often the table asks for news while a run is executing. */
const POLL_MS = 3000;

const path = (id: string) => `/campaigns/${id}`;

export const manageApi = {
  table: (query: TableQuery, cursor: string | null) => {
    const params = new URLSearchParams({ sort: query.sort });
    if (query.search) params.set("search", query.search);
    if (query.type) params.set("workflow", query.type);
    if (query.status === "archived") params.set("archived", "true");
    else if (query.status) params.set("status", query.status);
    if (cursor) params.set("cursor", cursor);
    return request<CampaignList>("GET", `/campaigns?${params}`);
  },
  attention: () => request<Attention[]>("GET", "/attention"),
  duplicate: (id: string, body: { name: string; texts: boolean }) =>
    request<Campaign>("POST", `${path(id)}/duplicate`, { body }),
  archive: (id: string) => request<Campaign>("POST", `${path(id)}/archive`),
  unarchive: (id: string) => request<Campaign>("POST", `${path(id)}/unarchive`),
  extent: (id: string) => request<Extent>("GET", `${path(id)}/extent`),
  remove: (id: string) => request<undefined>("DELETE", path(id)),
};

export function useTable(query: TableQuery) {
  return useInfiniteQuery({
    queryKey: [...keys.campaigns, "table", query],
    queryFn: ({ pageParam }) => manageApi.table(query, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next,
    placeholderData: keepPreviousData,
    refetchInterval: ({ state }) =>
      merge(state.data?.pages ?? []).some(isRunning) ? POLL_MS : false,
  });
}

export function useAttention() {
  return useQuery({
    queryKey: [...keys.campaigns, "attention"],
    queryFn: manageApi.attention,
    // A run that stops asks for a person, also while this page just stays open.
    refetchInterval: 15_000,
  });
}

function isRunning({ run_status }: CampaignSummary): boolean {
  return run_status === "running" || run_status === "starting";
}

/**
 * The campaigns of all pages, each one once. A page repeats a campaign that changed since the
 * page before: the later one is right, and it stands where that page puts it.
 */
export function merge(pages: CampaignList[]): CampaignSummary[] {
  const rows = new Map<string, CampaignSummary>();
  for (const campaign of pages.flatMap((page) => page.campaigns)) {
    rows.delete(campaign.id);
    rows.set(campaign.id, campaign);
  }
  return [...rows.values()];
}
