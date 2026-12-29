/** Saved audiences: a campaign that uses one takes its text over into the brief. */
import { useQuery } from "@tanstack/react-query";
import { request } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Audience = Schemas["AudienceInfo"];
export type AudienceProfile = Schemas["AudienceProfile"];
export type AudienceText = Schemas["AudienceText"];
export type AudienceUse = Schemas["AudienceUse"];
export type Persona = Schemas["Persona"];

/** A test compares them with docs/openapi.json. */
export const AUDIENCE_LIMITS = {
  name: 120,
  /** All parts together, as they go into a brief. */
  text: 2000,
  criteria: 10,
  criterion: 200,
  personas: 4,
  personaName: 120,
  persona: 800,
} as const;

export const AUDIENCES = ["audiences"];
const path = (id: string) => `/audiences/${id}`;

export const audiencesApi = {
  all: () => request<Audience[]>("GET", "/audiences"),
  one: (id: string) => request<Audience>("GET", path(id)),
  create: (profile: AudienceText, campaign: string | null) =>
    request<Audience>("POST", "/audiences", { body: { profile, from_campaign: campaign } }),
  change: (id: string, revision: number, profile: AudienceText) =>
    request<Audience>("PUT", path(id), { body: { revision, profile } }),
  remove: (id: string) => request<undefined>("DELETE", path(id)),
  draft: (campaign: string) =>
    request<AudienceProfile>("GET", `/campaigns/${campaign}/audience-draft`),
};

export function useAudiences() {
  return useQuery({ queryKey: AUDIENCES, queryFn: audiencesApi.all });
}

export function useAudience(id: string) {
  return useQuery({ queryKey: [...AUDIENCES, id], queryFn: () => audiencesApi.one(id) });
}

/** An audience from the brief of a campaign and what its last run found. Not saved. */
export function useAudienceDraft(campaign: string | null) {
  return useQuery({
    queryKey: ["campaign", campaign, "audience-draft"],
    queryFn: () => audiencesApi.draft(campaign ?? ""),
    enabled: campaign !== null,
    staleTime: 0,
    gcTime: 0,
  });
}
