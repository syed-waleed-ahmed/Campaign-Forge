/** Brand profiles: the voice, the words and the sentences that texts follow. */
import {
  type QueryKey,
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { type Campaign, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Brand = Schemas["BrandInfo"];
export type BrandProfile = Schemas["BrandProfile"];
export type Disclaimer = Schemas["Disclaimer"];
export type BrandCheck = Schemas["BrandCheckInfo"];
export type BrandDraft = Schemas["BrandDraftInfo"];
export type PublishedText = NonNullable<Disclaimer["required_in"]>[number];

/** The longest texts and lists of a profile. A test compares them with docs/openapi.json. */
export const BRAND_TEXTS = { name: 120, voice: 600, audience: 400, visual_style: 600 } as const;
export const BRAND_LISTS = {
  tone_words: { entries: 8, length: 60 },
  values: { entries: 8, length: 300 },
  guidelines: { entries: 10, length: 300 },
  avoid: { entries: 10, length: 300 },
  preferred_terms: { entries: 25, length: 60 },
  banned_terms: { entries: 25, length: 60 },
} as const;
export const DISCLAIMERS_LIMIT = 5;
export const DISCLAIMER_LIMIT = 300;

export const BRANDS = ["brands"];
/** What looks different after a brand was changed. */
export const FOLLOW_BRANDS: QueryKey[] = [
  keys.campaigns,
  ["campaign"],
  ["content"],
  ["suggestions"],
];
const POLL_MS = 1000;
const path = (id: string) => `/brands/${id}`;
const checkPath = (campaign: string) => `/campaigns/${campaign}/brand-check`;

export const brandsApi = {
  all: () => request<Brand[]>("GET", "/brands"),
  one: (id: string) => request<Brand>("GET", path(id)),
  create: (profile: BrandProfile) => request<Brand>("POST", "/brands", { body: profile }),
  change: (id: string, base: string, profile: BrandProfile) =>
    request<Brand>("PUT", path(id), { body: { base, profile } }),
  remove: (id: string) => request<undefined>("DELETE", path(id)),
  check: (campaign: string) => request<BrandCheck>("GET", checkPath(campaign)),
  startCheck: (campaign: string) => request<BrandCheck>("POST", checkPath(campaign)),
  /** Reads a page and waits for the draft that a model writes from it. */
  draft: async (url: string): Promise<BrandDraft> => {
    let draft = await request<BrandDraft>("POST", "/brands/drafts", { body: { url } });
    while (draft.running) {
      await new Promise((resolve) => setTimeout(resolve, POLL_MS));
      draft = await request<BrandDraft>("GET", `/brands/drafts/${draft.id}`);
    }
    return draft;
  },
};

export function useBrands() {
  return useQuery({ queryKey: BRANDS, queryFn: brandsApi.all });
}

export function useBrand(id: string) {
  return useQuery({ queryKey: [...BRANDS, id], queryFn: () => brandsApi.one(id) });
}

/** The rules of the campaign's brand. The answer is for the texts that the campaign has now. */
export function useBrandCheck(campaign: Campaign) {
  return useQuery({
    queryKey: checkKey(campaign),
    queryFn: () => brandsApi.check(campaign.id),
    placeholderData: keepPreviousData,
    staleTime: 0,
    refetchInterval: (query) => (query.state.data?.running ? POLL_MS : false),
  });
}

export function useStartBrandCheck(campaign: Campaign) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => brandsApi.startCheck(campaign.id),
    onSuccess: (check) => client.setQueryData(checkKey(campaign), check),
  });
}

function checkKey({ id, content }: Campaign) {
  return [...keys.campaign(id), "brand-check", content.map((text) => [text.id, text.version])];
}
