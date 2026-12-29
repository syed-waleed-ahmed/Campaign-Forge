import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type Campaign, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Strategy = Schemas["StrategyInfo"];
export type StrategyPart = Schemas["StrategyPartInfo"];

/** Asked for again whenever the campaign has something new that the answer depends on. */
export function useStrategy({ id, revision, run, content }: Campaign) {
  const done = run?.steps.filter((step) => step.status === "succeeded").length;
  const texts = content.map((item) => item.version).join();
  return useQuery({
    queryKey: [...keys.campaign(id), "strategy", revision, run?.id, run?.status, done, texts],
    queryFn: () => request<Strategy>("GET", `/campaigns/${id}/strategy`),
    placeholderData: keepPreviousData,
  });
}
