import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { type Session, api, isSignedOut } from "../api/client";
import { keys } from "../api/queries";
import { Field, Loading, PageTitle, Problem } from "../components/ui";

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
  const client = useQueryClient();
  const [key, setKey] = useState("");
  const link = useRef(new URLSearchParams(location.hash.slice(1)).get("token"));

  const signIn = useMutation({
    mutationFn: (credential: { key: string } | { link: string }) =>
      "link" in credential ? openLink(credential.link) : api.signIn(credential),
    onSuccess: async (session: Session) => {
      client.setQueryData(keys.session, session);
      const from = (location.state as { from?: string } | null)?.from;
      await navigate(from ?? "/", { replace: true });
    },
  });
  const { mutate } = signIn;

  useEffect(() => {
    const token = link.current;
    if (!token) return;
    link.current = null; // it works only once
    void navigate("/login", { replace: true }); // and does not belong in the history
    mutate({ link: token });
  }, [mutate, navigate]);

  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    mutate({ key: key.trim() });
  };

  if (signIn.isPending) return <Loading what="your campaigns" />;
  return (
    <main className="login">
      <PageTitle>Sign in</PageTitle>
      {signIn.error && <Problem title="You are not signed in" error={signIn.error} />}
      <form onSubmit={submit}>
        <Field
          label="API key"
          type="password"
          autoComplete="current-password"
          hint="One of the keys in CF_API_KEYS. The browser gets a session for a week and does not keep the key."
          value={key}
          onText={setKey}
          required
        />
        <button type="submit" className="primary">
          Sign in
        </button>
      </form>
      <p>
        On your own computer you need no key: open the link that <code>campaign-forge serve</code>{" "}
        prints. It works once, so start the command again for a new one.
      </p>
    </main>
  );
}
