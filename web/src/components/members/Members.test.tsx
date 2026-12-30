import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Member } from "../../api/members";
import type { Permission, Role } from "../../lib/may";
import { type Answers, openPage, refusal } from "../../pages/open-page";
import { SESSION } from "../../test-content";

const LATER = "2099-07-01T10:00:00Z";
const ADA: Member = {
  id: "mbr-1",
  name: "Ada Rossi",
  email: "ada@example.com",
  role: "owner",
  joined: true,
  link_expires_at: null,
  you: true,
};
const BEA: Member = {
  ...ADA,
  id: "mbr-2",
  name: "Bea Klein",
  email: "bea@example.com",
  role: "editor",
  joined: false,
  link_expires_at: LATER,
  you: false,
};
const ALL: Permission[] = ["read", "edit", "approve", "send", "delete", "members"];

function openAs(role: Role, permissions: Permission[], answers: Answers = {}) {
  return openPage("/settings", {
    "GET /session": [
      200,
      { ...SESSION, user: "member", name: "Ada Rossi", role, permissions, has_members: true },
    ],
    "GET /members": [200, [ADA, BEA]],
    "GET /sessions": [200, []],
    ...answers,
  });
}

it("invites somebody and shows the link once", async () => {
  const token = "a-secret-token";
  const { user, sent } = openAs("owner", ALL, {
    "POST /members": [201, { member: BEA, token, expires_at: LATER }],
  });
  const part = await screen.findByRole("region", { name: "Members" });
  await within(part).findByText("bea@example.com");
  expect(within(part).getByText(/^Invited, until/)).toBeTruthy();

  await user.click(within(part).getByRole("button", { name: "Invite somebody" }));
  const dialog = screen.getByRole("dialog", { name: "Invite somebody" });
  await user.type(within(dialog).getByLabelText("Name"), "Bea Klein");
  await user.type(within(dialog).getByLabelText("Email"), "bea@example.com");
  await user.click(within(dialog).getByRole("radio", { name: /^Approver/ }));
  await user.click(within(dialog).getByRole("button", { name: "Make the link" }));

  const link = await screen.findByLabelText<HTMLInputElement>("Link for Bea Klein");
  expect(link.value).toBe(`${window.location.origin}/join#token=${token}`);
  // The tests run at localhost, which nobody else can open.
  expect(screen.getByText(/opens on this computer only/)).toBeTruthy();
  expect(sent).toEqual([
    ["POST /members", { name: "Bea Klein", email: "bea@example.com", role: "approver" }],
  ]);
  await user.click(screen.getByRole("button", { name: "Done" }));
  expect(screen.queryByLabelText("Link for Bea Klein")).toBeNull();
});

it("changes a role, and says why it cannot", async () => {
  const last = "This is the last owner who can sign in. Make somebody else an owner first.";
  const { user, sent, answers } = openAs("owner", ALL, {
    "PATCH /members/mbr-1": [409, refusal("conflict", last)],
    "PATCH /members/mbr-2": [200, { ...BEA, role: "viewer" }],
  });
  await user.click(await screen.findByRole("button", { name: "Change Ada Rossi" }));
  await user.click(screen.getByRole("radio", { name: /^Viewer/ }));
  expect(screen.getByText(/^This is you/)).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Save the role" }));
  await screen.findByText(last);
  await user.click(screen.getByRole("button", { name: "Close" }));

  await user.click(screen.getByRole("button", { name: "Change Bea Klein" }));
  answers["GET /members"] = [200, [ADA, { ...BEA, role: "viewer" }]];
  await user.click(screen.getByRole("radio", { name: /^Viewer/ }));
  await user.click(screen.getByRole("button", { name: "Save the role" }));
  await screen.findByText("Bea Klein has the role Viewer now.");
  expect(sent.at(-1)).toEqual(["PATCH /members/mbr-2", { role: "viewer" }]);
});

it("asks before it removes a member", async () => {
  const { user, sent, answers } = openAs("owner", ALL, { "DELETE /members/mbr-2": [204, null] });
  await user.click(await screen.findByRole("button", { name: "Change Bea Klein" }));
  await user.click(screen.getByRole("button", { name: "Remove..." }));
  expect(sent).toEqual([]);
  answers["GET /members"] = [200, [ADA]];
  await user.click(screen.getByRole("button", { name: "Remove" }));
  await screen.findByText("Bea Klein is removed.");
  expect(screen.queryByText("bea@example.com")).toBeNull();
  expect(sent).toEqual([["DELETE /members/mbr-2", null]]);
});

it("lets every member change the own password", async () => {
  const { user, sent, answers } = openAs("viewer", ["read"], {
    "PUT /session/password": [
      403,
      refusal("wrong_password", "Your current password is not right."),
    ],
  });
  const part = await screen.findByRole("region", { name: "Your password" });
  // Only an owner sees who else is here.
  expect(screen.queryByRole("region", { name: "Members" })).toBeNull();
  const current = within(part).getByLabelText("Current password");
  await user.type(current, "old words");
  await user.type(within(part).getByLabelText("New password"), "four new words for it");
  await user.click(within(part).getByRole("button", { name: "Change the password" }));
  await within(part).findByText("Your current password is not right.");
  expect(document.activeElement).toBe(current);

  answers["PUT /session/password"] = answers["GET /session"] ?? [500, null];
  await user.click(within(part).getByRole("button", { name: "Change the password" }));
  await within(part).findByText(/^Your password is changed/);
  expect(sent.at(-1)).toEqual([
    "PUT /session/password",
    { current: "old words", new: "four new words for it" },
  ]);
  expect((current as HTMLInputElement).value).toBe("");
});

it("has no members and no password for one person alone", async () => {
  openPage("/settings", {
    "GET /session": [200, { ...SESSION, user: "local", permissions: ALL }],
    "GET /sessions": [200, []],
  });
  await screen.findByRole("region", { name: "Signed in" });
  expect(screen.queryByRole("region", { name: "Members" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Your password" })).toBeNull();
});
