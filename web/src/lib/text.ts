import type { BriefDraft, Run, RunStatus, Setting, Version } from "../api/client";

const MOMENT = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const NUMBER = new Intl.NumberFormat("en");

export function moment(iso: string): string {
  return MOMENT.format(new Date(iso));
}

/** "3 hours ago", "yesterday" or "in 5 days", and a date for what is further away than a week. */
export function ago(iso: string, now = Date.now()): string {
  const seconds = (new Date(iso).getTime() - now) / 1000;
  const far = Math.abs(seconds);
  if (far < 60) return "just now";
  if (far < 3600) return RELATIVE.format(Math.trunc(seconds / 60), "minute");
  if (far < 86_400) return RELATIVE.format(Math.trunc(seconds / 3600), "hour");
  if (far < 7 * 86_400) return RELATIVE.format(Math.trunc(seconds / 86_400), "day");
  return DAY.format(new Date(iso));
}

/** "1,200" */
export function number(value: number): string {
  return NUMBER.format(value);
}

export function count(value: number, one: string, many = `${one}s`): string {
  return `${NUMBER.format(value)} ${value === 1 ? one : many}`;
}

/** How long to wait, rounded up: "2 minutes". */
export function duration(seconds: number): string {
  if (seconds < 90) return count(Math.ceil(seconds), "second");
  if (seconds < 5400) return count(Math.ceil(seconds / 60), "minute");
  return count(Math.ceil(seconds / 3600), "hour");
}

/** "a, b and c" */
export function list(items: string[]): string {
  return items.length < 2
    ? items.join("")
    : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1] ?? ""}`;
}

export function capital(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A name from the data, for people: `call_to_action` is "call to action". */
export function words(name: string): string {
  return name.replaceAll("_", " ");
}

/** What the fields of the brief are called. */
export const BRIEF_LABELS: Record<keyof BriefDraft, string> = {
  product_name: "Product name",
  product_description: "Product description",
  target_audience: "Audience",
  goal: "Goal",
  tone: "Tone",
  channels: "Channels",
  objective: "Main objective",
  budget: "Budget",
  duration_weeks: "Duration in weeks",
  key_messages: "Key messages",
  exclusions: "Must not be said",
  language: "Language of the texts",
};

/** How a state is drawn: see `State`. */
export type Mark = "draft" | "open" | "active" | "waiting" | "warning" | "done" | "failed" | "skipped";

const RUNS: Record<RunStatus, [label: string, mark: Mark]> = {
  starting: ["Starting", "active"],
  pending: ["Starting", "active"],
  planning: ["Starting", "active"],
  running: ["Generating", "active"],
  waiting_for_approval: ["Waiting for approval", "waiting"],
  paused: ["Paused", "waiting"],
  interrupted: ["Interrupted", "waiting"],
  failed: ["Failed", "failed"],
  completed: ["Completed", "done"],
  cancelled: ["Cancelled", "skipped"],
};

export function runLabel(status: RunStatus): string {
  return RUNS[status][0];
}

export function runMark(status: RunStatus): Mark {
  return RUNS[status][1];
}

const STEPS: Record<string, [label: string, mark: Mark]> = {
  pending: ["to do", "open"],
  running: ["running", "active"],
  waiting_for_approval: ["waiting for approval", "waiting"],
  succeeded: ["done", "done"],
  taken_over: ["taken over", "done"],
  failed: ["failed", "failed"],
  skipped: ["not needed", "skipped"],
  cancelled: ["cancelled", "skipped"],
};

export function stepState(status: string): { label: string; mark: Mark } {
  const [label, mark] = STEPS[status] ?? [words(status), "open"];
  return { label, mark };
}

/** Whether the run has to end before another one can start. A failed one need not. */
export function blocksNewRun(run: Run | null): boolean {
  return run !== null && (run.running || (run.can_cancel && run.status !== "failed"));
}

const SETTINGS: Setting[] = ["brief", "brand", "sources"];

/** What has changed since any of these texts was written, each once. */
export function changedSettings(texts: { outdated_by: Setting[] }[]): Setting[] {
  return SETTINGS.filter((setting) => texts.some((text) => text.outdated_by.includes(setting)));
}

/** What a text was written for: "an older brief and brand", or "older sources" */
export function older(settings: Setting[]): string {
  const one = settings.filter((setting) => setting !== "sources");
  const parts = one.length > 0 ? [`an older ${list(one)}`] : [];
  return list(settings.includes("sources") ? [...parts, "older sources"] : parts);
}

/** "The brief", or "The brief and the brand" */
export function settingNames(settings: Setting[]): string {
  return capital(list(settings.map((setting) => `the ${setting}`)));
}

/** Where a version is from, and who saved it if the workspace has members. */
export function originLabel(version: Version): string {
  return version.saved_by ? `${origin(version)}, by ${version.saved_by}` : origin(version);
}

function origin(version: Version): string {
  switch (version.origin) {
    case "generated":
      return version.simulated
        ? "Generated by the offline demo"
        : `Generated by ${version.model ?? "a model"}`;
    case "edited":
      return "Edited";
    case "restored":
      return `Restored from version ${version.restored_from ?? "?"}`;
    case "copied":
      return "Copied from another campaign";
    case "refined":
      return version.simulated
        ? "Changed on request by the offline demo"
        : `Changed on request by ${version.model ?? "a model"}`;
    case "variation":
      return "Picked from options";
    case "corrected":
      return "Corrected from the fact sheet";
  }
}

/** The place of a field for people: `emails.1.subject` is "Email 2, subject". */
export function fieldLabel(path: string): string {
  const parts: string[] = [];
  for (const part of path.split(".")) {
    const last = parts[parts.length - 1];
    if (/^\d+$/.test(part) && last !== undefined) {
      const one = last.replace(/ies$/, "y").replace(/s$/, "");
      parts[parts.length - 1] = `${one} ${Number(part) + 1}`;
    } else {
      parts.push(words(part));
    }
  }
  return capital(parts.join(", "));
}
