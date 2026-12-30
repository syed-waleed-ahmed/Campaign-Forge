import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Webhook = Schemas["WebhookInfo"];
export type Delivery = Schemas["DeliveryInfo"];
type DeliveryList = Schemas["DeliveryList"];

/** One text of a campaign. */
export interface TextRef {
  campaign: string;
  item: string;
}

export const DELIVERIES = ["deliveries"];

/** It changes with a restart of the server only. */
export function useWebhook() {
  return useQuery({
    queryKey: ["webhook"],
    queryFn: () => request<Webhook>("GET", "/webhook"),
    staleTime: Infinity,
  });
}

/** What was sent and what waits, newest first: of one text to the webhook, or everything. */
export function useDeliveries(text?: TextRef, enabled = true) {
  return useInfiniteQuery({
    queryKey: [...DELIVERIES, text?.item ?? null],
    queryFn: ({ pageParam }) => {
      const search = new URLSearchParams();
      if (text) {
        search.set("campaign_id", text.campaign);
        search.set("content_id", text.item);
      }
      if (pageParam) search.set("before", pageParam);
      const list = text ? "/webhook/deliveries" : "/deliveries";
      return request<DeliveryList>("GET", search.size > 0 ? `${list}?${search}` : list);
    },
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_before,
    enabled,
    refetchInterval: (query) => pause(query.state.data?.pages.flatMap((page) => page.items) ?? []),
  });
}

/** It is on its way. One that waits for its next attempt has the error of the last one. */
export const isSending = (delivery: Delivery) => delivery.status === "waiting" && !delivery.error;

/** Asks often while an attempt is near, and now and then while one is hours away. */
export function pause(deliveries: Delivery[]): number | false {
  if (deliveries.some(isSending)) return 2_000;
  const next = deliveries.flatMap((delivery) =>
    delivery.next_attempt_at ? [Date.parse(delivery.next_attempt_at)] : [],
  );
  if (next.length === 0) return false;
  return Math.min(...next) - Date.now() < 60_000 ? 2_000 : 30_000;
}

/** Sends an approved version of a text. */
export function useSendText({ campaign, item }: TextRef) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (version: number) =>
      request<Delivery>("POST", `/campaigns/${campaign}/content/${item}/deliveries`, {
        body: { version },
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: DELIVERIES }),
  });
}

export function useRepeatDelivery() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      request<Delivery>("POST", `/webhook/deliveries/${encodeURIComponent(id)}/repeat`),
    onSuccess: () => client.invalidateQueries({ queryKey: DELIVERIES }),
  });
}
