import { createContext, useContext, useState } from "react";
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

/**
 * Whether the page is a form. It stays one until it is left, also if the person gets a role that
 * only reads meanwhile: it would take away what was typed. The server says why it is not saved.
 */
export function useMayWrite(): boolean {
  const may = useMay("edit");
  const [could] = useState(may);
  return may || could;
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
  {
    role: "owner",
    name: "Owner",
    about: "Also deletes campaigns and records of runs, and manages the members.",
  },
];

export function roleName(role: Role): string {
  return ROLES.find((one) => one.role === role)?.name ?? role;
}
