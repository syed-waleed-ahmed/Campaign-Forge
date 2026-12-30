import type { Metric, Metrics } from "../api/results";

export const METRICS: Record<Metric, { label: string; unit: "count" | "money" | "share" | "ratio" }> =
  {
    impressions: { label: "Impressions", unit: "count" },
    clicks: { label: "Clicks", unit: "count" },
    ctr: { label: "Click rate", unit: "share" },
    conversions: { label: "Conversions", unit: "count" },
    cvr: { label: "Conversion rate", unit: "share" },
    spend: { label: "Spend", unit: "money" },
    cpc: { label: "Cost per click", unit: "money" },
    cpa: { label: "Cost per conversion", unit: "money" },
    revenue: { label: "Revenue", unit: "money" },
    roas: { label: "Return on ad spend", unit: "ratio" },
    visits: { label: "Visits", unit: "count" },
    key_events: { label: "Key events", unit: "count" },
    key_events_per_visit: { label: "Key events per visit", unit: "ratio" },
  };

/** In the order of the tables. */
export const METRIC_NAMES = Object.keys(METRICS) as Metric[];

/** What web analytics counted on the website. The others are what a channel says about itself. */
export const SITE_METRICS = ["visits", "key_events", "key_events_per_visit"] as const;
export const CHANNEL_METRICS = METRIC_NAMES.filter((name) => !isOfSite(name));

export function isOfSite(metric: Metric): boolean {
  return (SITE_METRICS as readonly Metric[]).includes(metric);
}

/** A row of a file says nothing about visits. */
export type Numbers = Metrics & Partial<Record<(typeof SITE_METRICS)[number], number | null>>;

/** Whether one of the rows has one of these numbers. */
export function hasSome(rows: Numbers[], metrics: readonly Metric[]): boolean {
  return rows.some((row) => metrics.some((metric) => (row[metric] ?? null) !== null));
}

/** The counts of a file. Everything else is computed from them. */
export const MEASURES = ["impressions", "clicks", "conversions", "spend", "revenue"] as const;

export function metricText(metric: Metric, value: number): string {
  switch (METRICS[metric].unit) {
    case "count":
      return number(value, 0, 2);
    case "share":
      return share(value);
    case "money":
    case "ratio":
      // A click for less than a cent is not free.
      return number(value, 2, value > 0 && value < 0.1 ? 4 : 2);
  }
}

export function share(value: number): string {
  return `${number(value * 100, 0, 2)}%`;
}

function number(value: number, least: number, most: number): string {
  return new Intl.NumberFormat("en", {
    minimumFractionDigits: least,
    maximumFractionDigits: most,
  }).format(value);
}

const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const WEEKDAY = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

const SHORT = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

/** A day such as `2026-12-31`. It is the same day wherever the reader is. */
export function dayText(iso: string): string {
  return DAY.format(new Date(`${iso}T00:00:00Z`));
}

export function weekdayText(iso: string): string {
  return WEEKDAY.format(new Date(`${iso}T00:00:00Z`));
}

/** "7 Dec" */
export function shortDay(iso: string): string {
  return SHORT.format(new Date(`${iso}T00:00:00Z`));
}

export function daysText(first: string, last: string): string {
  return first === last ? dayText(first) : `${dayText(first)} to ${dayText(last)}`;
}

/** The days between two dates, counted without clocks. */
export function daysBetween(first: string, last: string): number {
  return Math.round((Date.parse(last) - Date.parse(first)) / 86_400_000);
}
