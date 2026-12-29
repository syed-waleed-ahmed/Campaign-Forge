import { useQuery } from "@tanstack/react-query";
import { request } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Settings = Schemas["SettingsInfo"];
export type ProviderUse = Schemas["ProviderUseInfo"];
export type OpenSession = Schemas["OpenSession"];

export const signOutEverywhere = () => request<undefined>("DELETE", "/sessions");

/** They change with a restart of the server only. */
export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => request<Settings>("GET", "/settings"),
  });
}

export function useOpenSessions() {
  return useQuery({
    queryKey: ["sessions"],
    queryFn: () => request<OpenSession[]>("GET", "/sessions"),
  });
}
