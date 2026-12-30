/** Posts for Buffer and emails for Brevo (ADR-070). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "./client";
import type { components } from "./schema";
import { DELIVERIES, type Delivery, pause } from "./webhook";

type Schemas = components["schemas"];
export type Connectors = Schemas["ConnectorsInfo"];
export type PostOffer = Schemas["PostOfferInfo"];
export type EmailOffer = Schemas["EmailOfferInfo"];
export type Channel = Schemas["ChannelInfo"];
export type Service = keyof Connectors;
/** What a person chose for a post or an email. */
export type Choice =
  | Omit<Schemas["PostRequest"], "version">
  | Omit<Schemas["EmailRequest"], "version">;

/** One post or email of a text, in one version. */
export interface PartRef {
  campaign: string;
  item: string;
  /** Its place in the text, from 1. */
  part: number;
  version: number;
}

export const NAMES: Record<Service, string> = { buffer: "Buffer", brevo: "Brevo" };
/** Where a person looks for what was made. No service gives an address for a draft. */
export const HOMES: Record<Service, string> = {
  buffer: "https://publish.buffer.com",
  brevo: "https://app.brevo.com",
};

/** Which service takes a part of this kind. */
export function serviceFor(kind: string): Service | null {
  if (kind === "content.social@1" || kind === "post") return "buffer";
  return kind === "content.email_sequence@1" || kind === "email" ? "brevo" : null;
}

/** It changes with a restart of the server only. */
export function useConnectors() {
  return useQuery({
    queryKey: ["connectors"],
    queryFn: () => request<Connectors>("GET", "/connectors"),
    staleTime: Infinity,
  });
}

/** The last delivery of every post and email of a campaign, for every version and channel. */
export function useSentParts(campaign: string, enabled: boolean) {
  return useQuery({
    queryKey: [...DELIVERIES, "parts", campaign],
    queryFn: () => request<Delivery[]>("GET", `/campaigns/${campaign}/deliveries`),
    enabled,
    refetchInterval: (query) => pause(query.state.data ?? []),
  });
}

const pathOf = ({ campaign, item, part }: PartRef, service: Service) =>
  `/campaigns/${campaign}/content/${item}/parts/${part}/${service}`;

/** What would go there, and to whom. Asks the service, so only when a person opens it. */
function useOffer<Offer>(ref: PartRef, service: Service, there: (offer: Offer) => Delivery[]) {
  return useQuery({
    queryKey: [...DELIVERIES, "offer", ref.item, ref.part, ref.version],
    queryFn: () => request<Offer>("GET", `${pathOf(ref, service)}?version=${ref.version}`),
    staleTime: 0,
    gcTime: 0,
    retry: false,
    refetchInterval: (query) => (query.state.data ? pause(there(query.state.data)) : false),
  });
}

export function usePostOffer(ref: PartRef) {
  return useOffer<PostOffer>(ref, "buffer", (offer) =>
    offer.channels.flatMap((channel) => channel.there ?? []),
  );
}

export function useEmailOffer(ref: PartRef) {
  return useOffer<EmailOffer>(ref, "brevo", (offer) => (offer.there ? [offer.there] : []));
}

export function useSendPart(ref: PartRef, service: Service) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (choice: Choice) =>
      request<Delivery>("POST", pathOf(ref, service), {
        body: { version: ref.version, ...choice },
      }),
    // Also after a refusal: it may say that another tab was faster.
    onSettled: () => client.invalidateQueries({ queryKey: DELIVERIES }),
  });
}
