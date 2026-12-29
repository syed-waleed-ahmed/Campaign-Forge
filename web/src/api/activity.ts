/** The log of a campaign (ADR-049). */
import { useInfiniteQuery } from "@tanstack/react-query";
import { request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
/** Only the fields that belong to its kind are filled. */
export type Activity = Required<Schemas["Activity"]>;
type ActivityPage = Omit<Schemas["ActivityPage"], "entries"> & { entries: Activity[] };

/** What happened to a campaign, newest first. What makes the campaign out of date does it to this. */
export function useActivity(campaign: string) {
  return useInfiniteQuery({
    queryKey: [...keys.campaign(campaign), "activity"],
    queryFn: ({ pageParam }) =>
      request<ActivityPage>(
        "GET",
        `/campaigns/${campaign}/activity${pageParam === null ? "" : `?before=${pageParam}`}`,
      ),
    initialPageParam: null as number | null,
    getNextPageParam: (page) => page.next,
    // Whatever a person did on another page is in it when they come here.
    staleTime: 0,
  });
}
