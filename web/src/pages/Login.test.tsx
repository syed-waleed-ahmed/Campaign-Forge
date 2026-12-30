import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { expect, it, vi } from "vitest";
import type { Session } from "../api/client";
import { createQueryClient } from "../api/queries";
import { routes } from "../app";
import { type Answers, openPage, refusal } from "./open-page";

const SESSION: Session = {
  user: "local",
  name: null,
  role: null,
  permissions: ["read", "edit", "approve", "send", "delete", "members"],
  has_members: false,
  expires_at: null,
  provider: "fake",
  simulated: true,
  version: "0",
};
const REFUSED = { error: { type: "unauthorized", message: "This sign-in link was used.", details: [] } };

function openUsedLink(session: [status: number, body: unknown]) {
  const answers: Record<string, [status: number, body: unknown]> = {
    "POST /session": [401, REFUSED],
    "GET /session": session,
    "GET /campaigns": [200, { campaigns: [], next: null }],
    "GET /campaign-types": [200, []],
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const [status, body] = answers[`${options.method ?? "GET"} ${url.replace("/api/v2", "")}`] ?? [
        404,
        null,
      ];
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
  const router = createMemoryRouter(routes, { initialEntries: ["/login#token=used"] });
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

it("opens the app for a used link if this browser is signed in already", async () => {
  openUsedLink([200, SESSION]);
  await screen.findByRole("heading", { name: "Campaigns" });
});

it("says that a used link does not sign in", async () => {
  openUsedLink([401, REFUSED]);
  await screen.findByText("You are not signed in");
  await screen.findByText("This sign-in link was used.");
});

const MEMBER: Session = {
  ...SESSION,
  user: "member",
  name: "Bea Klein",
  role: "viewer",
  permissions: ["read"],
  has_members: true,
  simulated: false,
};
const LISTS: Answers = {
  "GET /campaigns": [200, { campaigns: [], next: null }],
  "GET /campaign-types": [200, []],
  "GET /attention": [200, []],
};

it("asks a member for an email and a password", async () => {
  const wrong = refusal("wrong_password", "The email address or the password is not right.");
  const { user, sent, answers } = openPage("/login", {
    ...LISTS,
    "GET /session": [401, REFUSED],
    "GET /sign-in": [200, { password: true, min_password: 15 }],
    "POST /sign-in": [403, wrong],
  });
  await user.type(await screen.findByLabelText("Email"), "bea@example.com");
  await user.type(screen.getByLabelText("Password"), "a wrong password{Enter}");
  await screen.findByText("The email address or the password is not right.");
  // What was typed is still there, so only the mistake has to be corrected.
  expect(screen.getByLabelText<HTMLInputElement>("Email").value).toBe("bea@example.com");

  answers["POST /sign-in"] = [200, MEMBER];
  await user.type(screen.getByLabelText("Password"), "{Enter}");
  await screen.findByRole("heading", { name: "Campaigns" });
  expect(screen.getByText("Bea Klein")).toBeTruthy();
  expect(screen.getByText(/You can read everything here, but not change it/)).toBeTruthy();
  expect(sent.at(-1)).toEqual([
    "POST /sign-in",
    { email: "bea@example.com", password: "a wrong password" },
  ]);
});

it("does not speak of passwords where nobody has one", async () => {
  openPage("/login", { "GET /sign-in": [200, { password: false, min_password: 15 }] });
  await screen.findByLabelText("API key");
  expect(screen.queryByLabelText("Email")).toBeNull();
});

const LINK = {
  name: "Bea Klein",
  email: "bea@example.com",
  role: "editor",
  joined: false,
};

it("lets somebody who was invited choose a password", async () => {
  const { user, sent, answers, router } = openPage("/join#token=secret", {
    ...LISTS,
    "GET /sign-in": [200, { password: true, min_password: 15 }],
    "POST /sign-in/link": [200, LINK],
    "POST /sign-in/link/password": [422, refusal("weak_password", "Use at least 15 characters.")],
  });
  const password = await screen.findByLabelText("New password");
  expect(router.state.location.hash).toBe(""); // not in the history
  expect(screen.getByText("Editor")).toBeTruthy();
  await screen.findByText(/^At least 15 characters/);
  await user.type(password, "short");
  await user.click(screen.getByLabelText("Show the password"));
  expect((password as HTMLInputElement).type).toBe("text");
  await user.click(screen.getByRole("button", { name: "Save and sign in" }));
  await screen.findByText("Use at least 15 characters.");
  await waitFor(() => expect(document.activeElement).toBe(password));

  answers["POST /sign-in/link/password"] = [200, { ...MEMBER, role: "editor" }];
  await user.type(password, " but now it is long");
  await user.click(screen.getByRole("button", { name: "Save and sign in" }));
  await screen.findByRole("heading", { name: "Campaigns" });
  expect(sent.at(-1)).toEqual([
    "POST /sign-in/link/password",
    { token: "secret", password: "short but now it is long" },
  ]);
});

it("says that a link was used", async () => {
  openPage("/join#token=used", {
    "POST /sign-in/link": [404, refusal("not_found", "This link was used. Ask for a new one.")],
  });
  await screen.findByText("This link does not work");
  await screen.findByText("This link was used. Ask for a new one.");
  expect(screen.queryByLabelText("New password")).toBeNull();
});

it("asks for the whole link", async () => {
  openPage("/join", {});
  await screen.findByText("The address is not complete");
});
