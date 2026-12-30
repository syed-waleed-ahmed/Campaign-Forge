import { createContext, useContext } from "react";
import type { components } from "../api/schema";

export type Permission = components["schemas"]["Permission"];
export type Role = components["schemas"]["Role"];

/** What the person may do here. Without a sign-in, as in the public preview, it is everything. */
export const Permissions = createContext<readonly Permission[] | null>(null);

/**
 * Whether the person may do something, so that a page offers only what the server accepts. The
 * server decides again: src/campaign_forge/api/permissions.py has what each request needs.
 */
export function useMay(permission: Permission): boolean {
  const permissions = useContext(Permissions);
  return permissions === null || permissions.includes(permission);
}

/** Each role can do what the one before it can. */
export const ROLES: { role: Role; name: string; about: string }[] = [
  { role: "viewer", name: "Viewer", about: "Reads everything and downloads texts." },
  { role: "editor", name: "Editor", about: "Also writes: briefs, texts, runs and imports." },
  {
    role: "approver",
    name: "Approver",
    about: "Also approves texts, sets campaigns live and sends texts to other programs.",
  },
  { role: "owner", name: "Owner", about: "Also deletes campaigns and manages the members." },
];

export function roleName(role: Role): string {
  return ROLES.find((one) => one.role === role)?.name ?? role;
}
