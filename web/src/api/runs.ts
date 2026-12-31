import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { type RunStatus, request } from "./client";
import { FOLLOW_MS } from "./progress";
import { POLL_MS, keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type RunList = Schemas["RunList"];
export type RunListItem = Schemas["RunListItem"];
export type RunDetail = Schemas["RunDetail"];
export type RunStep = Schemas["RunStepInfo"];
export type StepDetail = Schemas["RunStepDetail"];
export type Claim = Schemas["ClaimInfo"];
export type Source = Schemas["SourceInfo"];
export type Call = Schemas["CallInfo"];

/** What a person says about a result that waits. `data` holds every field of a changed one. */
export type Decision =
  | { approve: true; comment: string; data?: Record<string, unknown> }
  | { approve: false; comment: string };

const run = (id: string) => `/runs/${encodeURIComponent(id)}`;
const step = (id: string, name: string) => `${run(id)}/steps/${encodeURIComponent(name)}`;

export const runs = {
  page: (status: RunStatus | null, cursor: string | null) => {
    const search = new URLSearchParams({
      ...(status && { status }),
      ...(cursor && { cursor }),
    });
    return request<RunList>("GET", `/runs${search.size > 0 ? `?${search.toString()}` : ""}`);
  },
  run: (id: string) => request<RunDetail>("GET", run(id)),
  step: (id: string, name: string) => request<StepDetail>("GET", step(id, name)),
  change: (id: string, action: "pause" | "resume" | "cancel") =>
    request<RunDetail>("POST", `${run(id)}/${action}`),
  remove: (id: string) => request<undefined>("DELETE", run(id)),
  decide: (id: string, name: string, { approve, ...body }: Decision) =>
    request<RunDetail>("POST", `${step(id, name)}/${approve ? "approve" : "reject"}`, { body }),
};

const runKeys = {
  list: ["runs"],
  run: (id: string) => ["run-details", id],
  step: (id: string, name: string) => ["run-details", id, "step", name],
};

export function useRuns(status: RunStatus | null) {
  return useInfiniteQuery({
    queryKey: [...runKeys.list, status],
    queryFn: ({ pageParam }) => runs.page(status, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next,
    refetchInterval: (query) =>
      query.state.data?.pages.some((page) => page.runs.some((run) => run.status === "running"))
        ? POLL_MS
        : false,
  });
}

export function useRun(id: string) {
  return useQuery({
    queryKey: runKeys.run(id),
    queryFn: () => runs.run(id),
    refetchInterval: (query) => (query.state.data?.running ? FOLLOW_MS : false),
  });
}

export function useRunStep(id: string, name: string) {
  return useQuery({
    queryKey: runKeys.step(id, name),
    queryFn: () => runs.step(id, name),
    // A step that waits can be decided once the steps beside it have finished.
    refetchInterval: ({ state: { data } }) =>
      data?.run_status === "running" && data.step.status === "waiting_for_approval"
        ? FOLLOW_MS
        : false,
  });
}

/** Forgets a run whose record was deleted, so that no page shows it again. */
export function useForgetRun() {
  const client = useQueryClient();
  return (id: string) => {
    client.removeQueries({ queryKey: runKeys.run(id) });
    void client.invalidateQueries({ queryKey: runKeys.list });
  };
}

/** Puts a run that a change returned where every page finds it. */
export function useStoreRun() {
  const client = useQueryClient();
  return (run: RunDetail) => {
    client.setQueryData(runKeys.run(run.id), run);
    void client.invalidateQueries({ queryKey: runKeys.list });
    void client.invalidateQueries({ queryKey: [...runKeys.run(run.id), "step"] });
    if (run.campaign) {
      void client.invalidateQueries({ queryKey: keys.campaign(run.campaign.id) });
      void client.invalidateQueries({ queryKey: keys.campaigns });
    }
  };
}
