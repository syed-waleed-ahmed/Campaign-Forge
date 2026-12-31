import type { components } from "./schema";

type Schemas = components["schemas"];
export type BriefDraft = Required<Schemas["BriefDraft"]>;
export type BriefOptions = Schemas["BriefOptions"];
export type Campaign = Omit<Schemas["CampaignDetail"], "brief"> & { brief: BriefDraft };
export type CampaignList = Schemas["CampaignList"];
export type CampaignSummary = Schemas["CampaignSummary"];
export type CampaignType = Schemas["CampaignTypeInfo"];
export type Check = Schemas["CheckInfo"];
export type Comparison = Schemas["ComparisonInfo"];
export type Content = Schemas["ContentDetail"];
export type ContentSummary = Schemas["ContentSummary"];
export type FieldChange = Schemas["FieldChangeInfo"];
export type Limits = Content["limits"];
export type Note = Schemas["NoteInfo"];
export type KeyMessage = Schemas["KeyMessageInfo"];
export type Assistant = Schemas["AssistantInfo"];
export type OptionsOffer = Schemas["OptionsInfo"];
export type Plan = Schemas["PlanInfo"];
export type Proposal = Schemas["ProposalInfo"];
export type Refinable = Schemas["RefineInfo"];
export type Turn = Schemas["TurnInfo"];
export type PlanStep = Plan["steps"][number];
export type Run = Schemas["RunInfo"];
export type RunStatus = Run["status"];
export type Session = Schemas["SessionInfo"];
export type Version = Schemas["VersionInfo"];

export type NewCampaign = Pick<Campaign, "name" | "workflow" | "brief"> & {
  brand_id?: string | null;
  audience?: Campaign["audience"];
  /** Without it, a saved campaign keeps its own. Another type starts with every step. */
  skip_steps?: string[] | undefined;
};
/** What a text can be older than. */
export type Setting = Content["outdated_by"][number];
export type CampaignChange = { revision: number } & Partial<
  NewCampaign & Pick<Campaign, "dates">
>;

/** What a run writes: by default only what is out of date. */
export interface Extent {
  /** Nothing is taken over from earlier runs. */
  fresh: boolean;
  /** The name of the one text that is written again. */
  only: string | null;
}

/** An answer that is not a success, or no answer at all (status 0). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly type: string,
    message: string,
    readonly details: string[] = [],
    /** Finds the log lines of the request. */
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function isConflict(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409;
}

/**
 * What the server says about a save that it refused because somebody else was first.
 * In a team, that names the member.
 */
export function conflictWords(error: unknown): string | undefined {
  return error instanceof ApiError && error.status === 409 ? error.message : undefined;
}

export function isGone(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

export function isSignedOut(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

/** The person has not the role for it, or not any more. */
export function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.type === "forbidden";
}

export interface Options {
  body?: unknown;
  headers?: Record<string, string>;
  /** Finish the request even if the page is closed meanwhile. */
  keepalive?: boolean;
  /** Gives up on the request when nobody waits for the answer any more. */
  signal?: AbortSignal;
}

/** What answers the requests of the app. The public preview has no server and brings its own. */
export interface Backend {
  send: (method: string, path: string, options: Options) => Promise<{ status: number; data: unknown }>;
  /** Where a download is. */
  fileUrl: (path: string) => string;
}

let backend: Backend = { send: askServer, fileUrl: (path) => `/api/v2${path}` };

export function answerWith(other: Backend): void {
  backend = other;
}

/** Where the page finds a file to download. */
export function fileUrl(path: string): string {
  return backend.fileUrl(path);
}

/** One request. A `Blob` is sent as it is, anything else as JSON. */
async function askServer(method: string, path: string, options: Options) {
  const { body } = options;
  const isFile = body instanceof Blob;
  let response: Response;
  try {
    response = await fetch(`/api/v2${path}`, {
      method,
      credentials: "same-origin",
      keepalive: options.keepalive ?? false,
      signal: options.signal ?? null,
      // The server wants this header with every change that uses the cookie.
      headers: {
        "X-CF-Client": "web",
        ...(body === undefined || isFile ? {} : { "Content-Type": "application/json" }),
        ...options.headers,
      },
      ...(body === undefined ? {} : { body: isFile ? body : JSON.stringify(body) }),
    });
  } catch {
    throw new ApiError(0, "offline", "The server does not answer. Check that it is running.");
  }
  const { status } = response;
  const data: unknown = status === 204 ? undefined : await response.json().catch(() => null);
  return { status, data };
}

export async function request<T>(method: string, path: string, options: Options = {}): Promise<T> {
  const { status, data } = await backend.send(method, path, options);
  if (status >= 200 && status < 300) return data as T;
  const error = (data as Schemas["ErrorResponse"] | null)?.error;
  throw new ApiError(
    status,
    error?.type ?? "http_error",
    error?.message ?? `The server answered with status ${status}.`,
    error?.details ?? [],
    error?.request_id ?? null,
  );
}

const content = (campaign: string, item: string) => `/campaigns/${campaign}/content/${item}`;

export const api = {
  session: () => request<Session>("GET", "/session"),
  signIn: (credential: { key: string } | { link: string }) =>
    request<Session>("POST", "/session", {
      headers:
        "key" in credential
          ? { "X-API-Key": credential.key }
          : { "X-CF-Login-Token": credential.link },
    }),
  signOut: () => request<undefined>("DELETE", "/session"),
  types: () => request<CampaignType[]>("GET", "/campaign-types"),
  briefOptions: () => request<BriefOptions>("GET", "/brief-options"),
  campaign: (id: string) => request<Campaign>("GET", `/campaigns/${id}`),
  create: (body: NewCampaign) =>
    request<Campaign>("POST", "/campaigns", { body, keepalive: true }),
  update: (id: string, body: CampaignChange) =>
    request<Campaign>("PATCH", `/campaigns/${id}`, { body, keepalive: true }),
  run: (id: string) => request<Run>("GET", `/campaigns/${id}/run`),
  plan: (id: string, { fresh, only }: Extent) => {
    const extent = only === null ? "" : `?only=${encodeURIComponent(only)}`;
    return request<Plan>("GET", `/campaigns/${id}/plan${fresh ? "?fresh=true" : extent}`);
  },
  generate: (id: string, body: { revision: number; expected_calls: number } & Extent) =>
    request<Campaign>("POST", `/campaigns/${id}/generate`, { body }),
  resume: (id: string) => request<Campaign>("POST", `/campaigns/${id}/resume`),
  cancel: (id: string) => request<Campaign>("POST", `/campaigns/${id}/cancel`),
  exportUrl: (id: string, format: "md" | "html" | "json") =>
    fileUrl(`/campaigns/${id}/export?format=${format}`),
  content: (campaign: string, item: string, version: number) =>
    request<Content>("GET", `${content(campaign, item)}?version=${version}`),
  versions: (campaign: string, item: string) =>
    request<Version[]>("GET", `${content(campaign, item)}/versions`),
  edit: (campaign: string, item: string, body: { base_version: number; data: object; note: string }) =>
    request<Content>("POST", `${content(campaign, item)}/versions`, { body }),
  check: (campaign: string, item: string, data: object, signal: AbortSignal) =>
    request<Check>("POST", `${content(campaign, item)}/check`, { body: { data }, signal }),
  restore: (campaign: string, item: string, number: number, base_version: number) =>
    request<Content>("POST", `${content(campaign, item)}/versions/${number}/restore`, {
      body: { base_version },
    }),
  compare: (campaign: string, item: string, old: number, newer: number) =>
    request<Comparison>("GET", `${content(campaign, item)}/compare?old=${old}&new=${newer}`),
  refinable: (campaign: string, item: string) =>
    request<Refinable>("GET", `${content(campaign, item)}/refine`),
  refine: (campaign: string, item: string, body: Schemas["RefineRequest"]) =>
    request<Campaign>("POST", `${content(campaign, item)}/refine`, { body }),
  askForOptions: (campaign: string, item: string, body: Schemas["OptionsRequest"]) =>
    request<Campaign>("POST", `${content(campaign, item)}/options`, { body }),
  pickOption: (campaign: string, item: string, options: string, body: Schemas["PickRequest"]) =>
    request<Content>("POST", `${content(campaign, item)}/options/${options}/pick`, { body }),
  dismissOptions: (campaign: string, item: string, options: string) =>
    request<undefined>("POST", `${content(campaign, item)}/options/${options}/dismiss`),
  assistant: (campaign: string) => request<Assistant>("GET", `/campaigns/${campaign}/assistant`),
  ask: (campaign: string, question: string, about: string | null) =>
    request<Assistant>("POST", `/campaigns/${campaign}/assistant/messages`, {
      body: { question, about },
    }),
  askAgain: (campaign: string) =>
    request<Assistant>("POST", `/campaigns/${campaign}/assistant/retry`),
  stopAnswer: (campaign: string) =>
    request<Assistant>("POST", `/campaigns/${campaign}/assistant/stop`),
  forgetConversation: (campaign: string) =>
    request<undefined>("DELETE", `/campaigns/${campaign}/assistant`),
  applyProposal: (campaign: string, proposal: string, revision: number) =>
    request<Campaign>("POST", `/campaigns/${campaign}/assistant/proposals/${proposal}/apply`, {
      body: { revision },
    }),
  dismissProposal: (campaign: string, proposal: string) =>
    request<undefined>("POST", `/campaigns/${campaign}/assistant/proposals/${proposal}/dismiss`),
};
