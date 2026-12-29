import {
  MutationCache,
  QueryCache,
  QueryClient,
  keepPreviousData,
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { ApiError, type Campaign, type Extent, type Run, api, isSignedOut } from "./client";

/** How often a list asks for news while a run is executing. */
export const POLL_MS = 3000;
/** How often the assistant's panel asks for an answer that is being written. */
const ANSWER_MS = 2000;

export function createQueryClient(): QueryClient {
  // A session can end while a page is open. Whatever request finds out, the frame of the page
  // then asks for the session again and says so.
  const checkSession = (error: unknown) => {
    if (isSignedOut(error)) void client.invalidateQueries({ queryKey: keys.session });
  };
  const client = new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        if (query.queryKey[0] !== keys.session[0]) checkSession(error);
      },
    }),
    mutationCache: new MutationCache({ onError: checkSession }),
    defaultOptions: {
      queries: {
        staleTime: 5_000,
        // An answer like "not found" does not change by asking again.
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  });
  return client;
}

export const keys = {
  session: ["session"],
  campaigns: ["campaigns"],
  campaign: (id: string) => ["campaign", id],
  plan: (id: string, revision: number, extent: Extent) => ["campaign", id, "plan", revision, extent],
  versions: (id: string, item: string, newest: number) => ["campaign", id, "versions", item, newest],
  content: (id: string, item: string, version: number) => ["content", id, item, version],
  refinable: (id: string, item: string, newest: number, run: Run | null) => [
    "campaign",
    id,
    "refinable",
    item,
    newest,
    run?.id,
    run?.status,
  ],
  assistant: (id: string) => ["campaign", id, "assistant"],
  comparison: (id: string, item: string, old: number, newer: number) => [
    "comparison",
    id,
    item,
    old,
    newer,
  ],
};

export function useSession() {
  return useQuery({ queryKey: keys.session, queryFn: api.session, staleTime: 60_000 });
}

export function useCampaignTypes() {
  return useQuery({ queryKey: ["types"], queryFn: api.types, staleTime: Infinity });
}

/** What the optional fields of a brief can be. */
export function useBriefOptions() {
  return useQuery({ queryKey: ["brief-options"], queryFn: api.briefOptions, staleTime: Infinity });
}

export function useCampaigns() {
  return useInfiniteQuery({
    queryKey: keys.campaigns,
    queryFn: ({ pageParam }) => api.campaigns(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next,
    refetchInterval: (query) =>
      query.state.data?.pages.some((page) =>
        page.campaigns.some((c) => c.run_status === "running" || c.run_status === "starting"),
      )
        ? POLL_MS
        : false,
  });
}

export function useCampaign(id: string, enabled = true) {
  return useQuery({ queryKey: keys.campaign(id), queryFn: () => api.campaign(id), enabled });
}

/** Puts a campaign that a change returned where every page finds it. */
export function useStoreCampaign() {
  const client = useQueryClient();
  return (campaign: Campaign) => {
    client.setQueryData(keys.campaign(campaign.id), campaign);
    void client.invalidateQueries({ queryKey: keys.campaigns });
    // The notes on a text name what the brief excludes, so they are asked for again.
    void client.invalidateQueries({ queryKey: ["content", campaign.id] });
  };
}

export function usePlan(id: string, revision: number, extent: Extent, enabled: boolean) {
  return useQuery({
    queryKey: keys.plan(id, revision, extent),
    queryFn: () => api.plan(id, extent),
    enabled,
    // An edited text changes the plan, but not the revision of the campaign.
    staleTime: 0,
    placeholderData: keepPreviousData,
  });
}

/** One version of a text. It never changes, but its notes do: a fact or the brief can. */
export function useContent(campaign: string, item: string, version: number) {
  return useQuery({
    queryKey: keys.content(campaign, item, version),
    queryFn: () => api.content(campaign, item, version),
    placeholderData: keepPreviousData,
  });
}

export function useVersions(campaign: string, item: string, newest: number) {
  return useQuery({
    queryKey: keys.versions(campaign, item, newest),
    queryFn: () => api.versions(campaign, item),
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

export function useComparison(campaign: string, item: string, old: number, newer: number) {
  return useQuery({
    queryKey: keys.comparison(campaign, item, old, newer),
    queryFn: () => api.compare(campaign, item, old, newer),
    staleTime: Infinity,
  });
}

/** What can be asked for in a text. `run` is the campaign's last run, if it was for this text. */
export function useRefinable(campaign: string, item: string, newest: number, run: Run | null) {
  return useQuery({
    queryKey: keys.refinable(campaign, item, newest, run),
    queryFn: () => api.refinable(campaign, item),
    placeholderData: keepPreviousData,
  });
}

export function useAssistant(campaign: string) {
  return useQuery({
    queryKey: keys.assistant(campaign),
    queryFn: () => api.assistant(campaign),
    refetchInterval: (query) =>
      query.state.data?.turns.at(-1)?.state === "working" ? ANSWER_MS : false,
  });
}
