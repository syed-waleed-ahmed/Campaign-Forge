import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fileUrl, request } from "./client";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type CalendarEntry = Schemas["CalendarEntryInfo"];
export type Calendar = Schemas["CalendarInfo"];
export type Day = Schemas["DayInfo"];
export type Import = Schemas["PerformanceImport"];
export type Link = Schemas["LinkInfo"];
export type Links = Schemas["LinksInfo"];
export type Metrics = Schemas["MetricsInfo"];
export type Overlap = Schemas["OverlapInfo"];
export type Preview = Schemas["PreviewInfo"];
export type ResultMetrics = Schemas["ResultMetricsInfo"];
export type Results = Schemas["ResultsInfo"];
export type Target = Schemas["TargetInfo"];
export type TestPlan = Schemas["TestPlanInfo"];
export type TextComparison = Schemas["TextComparisonInfo"];
export type TextResult = Schemas["TextResultInfo"];
export type Metric = Target["metric"];
export type Rate = TestPlan["rate"];

/** The bytes of a chosen file. They are read once, so what is saved is what was shown. */
export interface ChosenFile {
  name: string;
  data: Blob;
}

export interface Comparing {
  first: string;
  second: string;
  rate: Rate;
  lift: number;
}

export type ExportFile = "ads.csv" | "social-calendar.csv" | "calendar.ics" | "emails.zip";

const path = (campaign: string) => `/campaigns/${campaign}`;

/** `dayFirst` stays out of the address unless the user had to answer how to read the dates. */
function fileQuery(name: string | null, dayFirst: boolean | null): string {
  const query = new URLSearchParams();
  if (name !== null) query.set("name", name);
  if (dayFirst !== null) query.set("day_first", String(dayFirst));
  return query.size > 0 ? `?${query.toString()}` : "";
}

export const resultsApi = {
  results: (id: string) => request<Results>("GET", `${path(id)}/results`),
  preview: (id: string, file: ChosenFile, dayFirst: boolean | null) =>
    request<Preview>("POST", `${path(id)}/results/preview${fileQuery(null, dayFirst)}`, {
      body: file.data,
    }),
  save: (id: string, file: ChosenFile, dayFirst: boolean | null) =>
    request<Results>("POST", `${path(id)}/results/imports${fileQuery(file.name, dayFirst)}`, {
      body: file.data,
    }),
  deleteImport: (id: string, entry: string) =>
    request<Results>("DELETE", `${path(id)}/results/imports/${entry}`),
  setTarget: (id: string, metric: Metric, value: number) =>
    request<Results>("PUT", `${path(id)}/results/targets/${metric}`, { body: { value } }),
  deleteTarget: (id: string, metric: Metric) =>
    request<Results>("DELETE", `${path(id)}/results/targets/${metric}`),
  compare: (id: string, what: Comparing) =>
    request<TextComparison>(
      "GET",
      `${path(id)}/results/compare?${new URLSearchParams({ ...what, lift: String(what.lift) }).toString()}`,
    ),
  links: (id: string) => request<Links>("GET", `${path(id)}/links`),
  setLandingPage: (id: string, url: string) =>
    request<Links>("PUT", `${path(id)}/landing-page`, { body: { url } }),
  calendar: (id: string) => request<Calendar>("GET", `${path(id)}/calendar`),
  exportUrl: (id: string, file: ExportFile) => fileUrl(`${path(id)}/exports/${file}`),
};

const keys = {
  results: (id: string) => ["campaign", id, "results"],
  comparison: (id: string, what: Comparing) => ["campaign", id, "results", "compare", what],
  links: (id: string) => ["campaign", id, "links"],
  calendar: (id: string) => ["campaign", id, "calendar"],
};

export function useResults(id: string) {
  return useQuery({ queryKey: keys.results(id), queryFn: () => resultsApi.results(id) });
}

/** A change of the results. What it answers is what every part of the page then shows. */
export function useChangeResults<T>(id: string, change: (value: T) => Promise<Results>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: (results) => {
      client.setQueryData(keys.results(id), results);
      // Comparisons of texts are made from the same numbers.
      void client.invalidateQueries({ queryKey: [...keys.results(id), "compare"] });
    },
  });
}

export function useTextComparison(id: string, what: Comparing, enabled: boolean) {
  return useQuery({
    queryKey: keys.comparison(id, what),
    queryFn: () => resultsApi.compare(id, what),
    enabled,
  });
}

export function useLinks(id: string) {
  return useQuery({ queryKey: keys.links(id), queryFn: () => resultsApi.links(id) });
}

export function useSetLandingPage(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (url: string) => resultsApi.setLandingPage(id, url),
    onSuccess: (links) => client.setQueryData(keys.links(id), links),
  });
}

export function useCalendar(id: string) {
  return useQuery({ queryKey: keys.calendar(id), queryFn: () => resultsApi.calendar(id) });
}
