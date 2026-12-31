import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import { ApiError } from "../api/client";
import { type SignInLink, membersApi, useSignInLink, useStartSession } from "../api/members";
import { NewPassword } from "../components/members/NewPassword";
import { Field, Loading, Notice, PageTitle, Problem, focusProblem } from "../components/ui";
import { type Role, roleName } from "../lib/may";

/** For somebody who does not see the other roles. */
const CAN: Record<Role, string> = {
  viewer: "You can read everything and download the texts.",
  editor: "You can write briefs and texts, start runs and import results.",
  approver: "You can write, approve texts, set campaigns live and send texts to other programs.",
  owner: "You can do everything, also delete campaigns and manage the members.",
};

/** What an invitation opens, or a link for a new password. The link works once. */
export function Join() {
  const navigate = useNavigate();
  const { hash } = useLocation();
  const [token] = useState(() => new URLSearchParams(hash.slice(1)).get("token"));
  const link = useSignInLink(token);

  useEffect(() => {
    if (hash) void navigate("/join", { replace: true }); // it does not belong in the history
  }, [hash, navigate]);

  return (
    <main className="login">
      <PageTitle>Choose a password</PageTitle>
      {token === null ? (
        <Notice kind="warning" title="The address is not complete">
          Open the link again that an owner gave you. It works only as a whole.
        </Notice>
      ) : link.data ? (
        <PasswordForm token={token} link={link.data} />
      ) : link.error ? (
        <Refusal error={link.error} retry={() => void link.refetch()} />
      ) : (
        <Loading what="your link" />
      )}
    </main>
  );
}

const isUsed = (error: unknown) => error instanceof ApiError && error.status === 404;

function Refusal({ error, retry }: { error: Error; retry: () => void }) {
  if (!isUsed(error)) return <Problem title="The link could not be opened" error={error} retry={retry} />;
  return (
    <Notice
      kind="error"
      title="This link does not work"
      actions={
        <Link className="button" to="/login">
          Sign in
        </Link>
      }
    >
      {error.message}
    </Notice>
  );
}

function PasswordForm({ token, link }: { token: string; link: SignInLink }) {
  const navigate = useNavigate();
  const start = useStartSession();
  const form = useRef<HTMLFormElement>(null);
  const [password, setPassword] = useState("");
  const choose = useMutation({
    mutationFn: () => membersApi.choosePassword({ token, password }),
    onSuccess: async (session) => {
      start(session);
      await navigate("/", { replace: true });
    },
  });
  const { error } = choose;
  const weak = error instanceof ApiError && error.type === "weak_password" ? error.message : undefined;
  useEffect(() => {
    if (weak) focusProblem(form.current);
  }, [weak, choose.submittedAt]);

  if (isUsed(error) && error) return <Refusal error={error} retry={choose.reset} />;
  return (
    <>
      <p>
        {link.joined ? (
          <>
            This link is for a new password for <strong>{link.name}</strong>. When you save it, the
            old one stops working and you are signed out everywhere else.
          </>
        ) : (
          <>
            You are invited as <strong>{link.name}</strong>, with the role{" "}
            <strong>{roleName(link.role)}</strong>. {CAN[link.role]}
          </>
        )}
      </p>
      {error && !weak && <Problem title="The password was not saved" error={error} />}
      <form
        ref={form}
        onSubmit={(event: SubmitEvent) => {
          event.preventDefault();
          choose.mutate();
        }}
      >
        <Field
          label="Email"
          hint="You sign in with it."
          type="email"
          // So that a password manager keeps the two together.
          autoComplete="username"
          value={link.email}
          onText={() => undefined}
          readOnly
        />
        <NewPassword value={password} onText={setPassword} error={weak} />
        <button type="submit" className="primary" disabled={choose.isPending}>
          Save and sign in
        </button>
      </form>
    </>
  );
}
