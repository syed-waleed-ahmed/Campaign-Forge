import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type Campaign, type Run, api } from "./client";
import { keys } from "./queries";

/** How often a page asks how far a run is (ADR-052). A hidden page does not ask. */
export const FOLLOW_MS = 2000;

/**
 * Follows the run of a campaign while it executes. An answer is small and holds only the run.
 * The texts are read again when one more is finished or the run has stopped. Every answer is the
 * whole state, so after a lost connection nothing is missing.
 */
export function useRunProgress(campaign: Campaign | null) {
  const client = useQueryClient();
  const id = campaign?.id ?? "";
  return useQuery({
    queryKey: ["run", id],
    queryFn: async () => {
      const run = await api.run(id);
      const key = keys.campaign(id);
      const known = client.getQueryData<Campaign>(key);
      const state = client.getQueryState(key);
      if (known?.run && state && !hasNews(known.run, run)) {
        // Only the run is new. The rest is as old as it was.
        client.setQueryData(key, { ...known, run }, { updatedAt: state.dataUpdatedAt });
      } else {
        await client.invalidateQueries({ queryKey: key });
      }
      return run;
    },
    enabled: campaign?.run?.running ?? false,
    refetchInterval: FOLLOW_MS,
    staleTime: 0,
    gcTime: 0,
  });
}

function hasNews(known: Run, run: Run): boolean {
  return known.id !== run.id || !run.running || known.texts.length !== run.texts.length;
}
