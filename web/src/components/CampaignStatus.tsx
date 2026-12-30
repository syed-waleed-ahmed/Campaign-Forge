import type { Campaign } from "../api/client";
import type { CampaignStatus as Status } from "../api/launch";
import type { Mark } from "../lib/text";
import { State } from "./ui";

export const STATUSES: Record<Status, { name: string; mark: Mark }> = {
  draft: { name: "Draft", mark: "draft" },
  planned: { name: "Planned", mark: "open" },
  active: { name: "Active", mark: "active" },
  completed: { name: "Completed", mark: "done" },
};

/** The status of a campaign, beside its name. */
export function CampaignStatus({ campaign }: { campaign: Campaign }) {
  if (campaign.content.length === 0) return null;
  const { name, mark } = STATUSES[campaign.status];
  return <State mark={mark}>{name}</State>;
}
