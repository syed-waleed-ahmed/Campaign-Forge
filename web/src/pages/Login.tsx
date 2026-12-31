import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { type Session, api, isSignedOut } from "../api/client";
import { membersApi, useSignInOptions, useStartSession } from "../api/members";
import { Field, Loading, PageTitle, Problem } from "../components/ui";

type Credential = { key: string } | { link: string } | { email: string; password: string };

/** A link works once, but whoever opens it again is often signed in already. */
async function openLink(link: string): Promise<Session> {
  try {
    return await api.signIn({ link });
  } catch (error) {
    if (!isSignedOut(error)) throw error;
    return api.session().catch(() => {
      throw error;
    });
  }
}

export function Login() {
  const navigate = useNavigate();
  const location = useLocation();
  const options = useSignInOptions();
  const start = useStartSession();
  const link = useRef(new URLSearchParams(location.hash.slice(1)).get("token"));

  const signIn = useMutation({
    mutationFn: (credential: Credential) => {
      if ("link" in credential) return openLink(credential.link);
      return "key" in credential ? api.signIn(credential) : membersApi.signIn(credential);
    },
    onSuccess: async (session: Session) => {
      start(session);
      const from = (location.state as { from?: string } | null)?.from;
      await navigate(from ?? "/", { replace: true });
    },
  });
  const { mutate, isPending } = signIn;

  useEffect(() => {
    const token = link.current;
    if (!token) return;
    link.current = null; // it works only once
    void navigate("/login", { replace: true }); // and does not belong in the history
    mutate({ link: token });
  }, [mutate, navigate]);

  if (options.isPending || (isPending && "link" in signIn.variables)) {
    return (
      <main>
        <Loading what="your campaigns" />
      </main>
    );
  }
  const keyForm = <KeyForm busy={isPending} onSubmit={(key) => mutate({ key })} />;
  const ownComputer = (
    <p>
      On your own computer you need no key: open the link that <code>campaign-forge serve</code>{" "}
      prints. It works once, so start the command again for a new one.
    </p>
  );
  return (
    <main className="login">
      <PageTitle>Sign in</PageTitle>
      {signIn.error && <Problem title="You are not signed in" error={signIn.error} />}
      {options.data?.password ? (
        <>
          <PasswordForm busy={isPending} onSubmit={mutate} />
          <p>Did you forget your password? An owner can make a new link for you.</p>
          <details>
            <summary>Sign in with an API key</summary>
            {keyForm}
            {ownComputer}
          </details>
        </>
      ) : (
        <>
          {keyForm}
          {ownComputer}
        </>
      )}
    </main>
  );
}

function PasswordForm({
  busy,
  onSubmit,
}: {
  busy: boolean;
  onSubmit: (credential: { email: string; password: string }) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  return (
    <form
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        onSubmit({ email, password });
      }}
    >
      <Field
        label="Email"
        type="email"
        autoComplete="username"
        value={email}
        onText={setEmail}
        required
      />
      <Field
        label="Password"
        type="password"
        autoComplete="current-password"
        value={password}
        onText={setPassword}
        required
      />
      <button type="submit" className="primary" disabled={busy}>
        Sign in
      </button>
    </form>
  );
}

function KeyForm({ busy, onSubmit }: { busy: boolean; onSubmit: (key: string) => void }) {
  const [key, setKey] = useState("");
  return (
    <form
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        onSubmit(key.trim());
      }}
    >
      <Field
        label="API key"
        type="password"
        autoComplete="current-password"
        hint="One of the keys in CF_API_KEYS. The browser gets a session for a week and does not keep the key."
        value={key}
        onText={setKey}
        required
      />
      <button type="submit" className="primary" disabled={busy}>
        Sign in
      </button>
    </form>
  );
}
