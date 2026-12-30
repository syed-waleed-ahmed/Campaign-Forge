import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Role } from "../lib/may";
import { type Session, request } from "./client";
import { keys } from "./queries";
import type { components } from "./schema";

type Schemas = components["schemas"];
export type Member = Schemas["MemberInfo"];
export type MemberLink = Schemas["MemberLinkInfo"];
export type SignInLink = Schemas["SignInLinkInfo"];

export const membersApi = {
  signIn: (body: { email: string; password: string }) =>
    request<Session>("POST", "/sign-in", { body }),
  choosePassword: (body: { token: string; password: string }) =>
    request<Session>("POST", "/sign-in/link/password", { body }),
  changePassword: (body: { current: string; new: string }) =>
    request<Session>("PUT", "/session/password", { body }),
  invite: (body: { name: string; email: string; role: Role }) =>
    request<MemberLink>("POST", "/members", { body }),
  setRole: (id: string, role: Role) =>
    request<Member>("PATCH", `/members/${id}`, { body: { role } }),
  newLink: (id: string) => request<MemberLink>("POST", `/members/${id}/link`),
  remove: (id: string) => request<undefined>("DELETE", `/members/${id}`),
};

const SIGN_IN = "sign-in";
const MEMBERS = ["members"];

/** Whether somebody can sign in here with a password. */
export function useSignInOptions() {
  return useQuery({
    queryKey: [SIGN_IN],
    queryFn: () => request<Schemas["SignInOptions"]>("GET", "/sign-in"),
    staleTime: Infinity,
  });
}

/** Whom an invitation is for. It is asked for in a POST: an address would be in the log. */
export function useSignInLink(token: string | null) {
  return useQuery({
    queryKey: [SIGN_IN, token],
    queryFn: () => request<SignInLink>("POST", "/sign-in/link", { body: { token } }),
    enabled: token !== null,
    staleTime: Infinity,
    gcTime: 0,
  });
}

/** Goes on with a new session, and with nothing that the one before it has loaded. */
export function useStartSession() {
  const client = useQueryClient();
  return (session: Session) => {
    client.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== SIGN_IN });
    client.setQueryData(keys.session, session);
  };
}

export function useMembers() {
  return useQuery({ queryKey: MEMBERS, queryFn: () => request<Member[]>("GET", "/members") });
}

/** Changes a member, or adds one. The list is asked for again, whether it worked or not. */
export function useChangeMembers<Input, Result>(change: (input: Input) => Promise<Result>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSettled: async () => {
      await client.invalidateQueries({ queryKey: MEMBERS });
      // Owners can change themselves too.
      await client.invalidateQueries({ queryKey: keys.session });
    },
  });
}
