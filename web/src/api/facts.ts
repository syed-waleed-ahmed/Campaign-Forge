/** The fact sheet, and notes that a person marks as right. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type Campaign, type Content, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";
import { DELIVERIES } from "./webhook";

type Schemas = components["schemas"];
export type FactSheet = Schemas["FactSheetInfo"];
export type Fact = Schemas["FactInfo"];
export type FactKind = Schemas["FactKind"];
export type Given = Schemas["GivenInfo"];
export type OldText = Schemas["OldTextInfo"];
export type OldBrief = Schemas["OldBriefInfo"];
export type OldValue = Schemas["OldValueInfo"];
export type FactValues = Required<Omit<Schemas["FactCreate"], "replaces">>;

const facts = (campaign: string) => `/campaigns/${campaign}/facts`;
const accepted = (campaign: string, item: string) =>
  `/campaigns/${campaign}/content/${item}/accepted`;
// Part of the campaign: what makes the campaign out of date does it to its facts too.
const key = (campaign: string) => [...keys.campaign(campaign), "facts"];

export const factsApi = {
  sheet: (campaign: string) => request<FactSheet>("GET", facts(campaign)),
  add: (campaign: string, body: FactValues & { replaces: string | null }) =>
    request<FactSheet>("POST", facts(campaign), { body }),
  update: (campaign: string, id: string, body: FactValues & { revision: number }) =>
    request<FactSheet>("PUT", `${facts(campaign)}/${id}`, { body }),
  remove: (campaign: string, fact: Fact) =>
    request<FactSheet>("DELETE", `${facts(campaign)}/${fact.id}?revision=${fact.revision}`),
  replace: (campaign: string, fact: Fact, text: OldText) =>
    request<Content>("POST", `${facts(campaign)}/${fact.id}/replace`, {
      body: { revision: fact.revision, content_id: text.content_id, base_version: text.version },
    }),
  replaceInBrief: (campaign: string, fact: Fact, brief: OldBrief) =>
    request<Campaign>("POST", `${facts(campaign)}/${fact.id}/replace-in-brief`, {
      body: { revision: fact.revision, campaign_revision: brief.revision },
    }),
  accept: (campaign: string, item: string, quote: string) =>
    request<Content>("POST", accepted(campaign, item), { body: { quote } }),
  undoAccept: (campaign: string, item: string, id: string) =>
    request<Content>("DELETE", `${accepted(campaign, item)}/${id}`),
};

export function useFacts(campaign: string) {
  return useQuery({ queryKey: key(campaign), queryFn: () => factsApi.sheet(campaign) });
}

/** Asks for the campaign again after a change that touches more than one of its pages. */
export function useRefresh(campaign: string) {
  const client = useQueryClient();
  return () => {
    void client.invalidateQueries({ queryKey: keys.campaign(campaign) });
    void client.invalidateQueries({ queryKey: ["content", campaign] });
    void client.invalidateQueries({ queryKey: keys.campaigns });
  };
}

/** Puts the fact sheet that a change returned on the page. The notes on the texts follow. */
export function useStoreFacts(campaign: string) {
  const client = useQueryClient();
  const refresh = useRefresh(campaign);
  return (sheet: FactSheet) => {
    client.setQueryData(key(campaign), sheet);
    refresh();
  };
}

/** Puts the text that a decision about it returned on the page. */
export function useStoreText(campaign: string) {
  const client = useQueryClient();
  const refresh = useRefresh(campaign);
  return (content: Content) => {
    client.setQueryData(keys.content(campaign, content.id, content.version.number), content);
    refresh();
    // A server can send a text to its webhook as soon as it is approved.
    void client.invalidateQueries({ queryKey: DELIVERIES });
  };
}
