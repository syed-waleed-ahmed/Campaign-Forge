import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { type ReactNode, useEffect, useRef } from "react";
import {
  Navigate,
  NavigationType,
  Outlet,
  useLocation,
  useNavigate,
  useNavigationType,
} from "react-router";
import { type Session, api, isSignedOut } from "../api/client";
import { keys, useSession } from "../api/queries";
import { Permissions, roleName } from "../lib/may";
import { Navigation } from "./Navigation";
import { Loading, Notice, Problem } from "./ui";

/** Every page for someone who is signed in. */
export function Shell() {
  const session = useSession();
  const location = useLocation();
  const navigate = useNavigate();
  const client = useQueryClient();
  const signOut = useMutation({
    mutationFn: api.signOut,
    onSuccess: async () => {
      await navigate("/login");
      client.clear();
    },
  });

  if (session.isPending) {
    return (
      <main>
        <Loading what="Campaign Forge" />
      </main>
    );
  }
  const signedOut = isSignedOut(session.error);
  if (!session.data) {
    if (signedOut) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
    return (
      <main>
        <Problem
          title="Campaign Forge could not start"
          error={session.error}
          retry={() => void session.refetch()}
        />
      </main>
    );
  }
  const { simulated, permissions } = session.data;
  const readsOnly = !permissions.includes("edit");
  return (
    <Permissions value={permissions}>
      <Frame
        account={
          <>
            <Who session={session.data} />
            <button
              type="button"
              className="quiet"
              title="Sign out"
              onClick={() => signOut.mutate()}
              disabled={signOut.isPending}
            >
              <LogOut />
              <span className="name">Sign out</span>
            </button>
          </>
        }
        banner={
          (simulated || readsOnly) && (
            <>
              {simulated && (
                <p>
                  <strong>Simulated.</strong> The offline demo answers, not a model. Its texts show
                  how the app works and are not meant to be used.
                </p>
              )}
              {readsOnly && (
                <p className="reads-only">
                  <strong>You can read everything here, but not change it.</strong> An owner can give
                  you another role.
                </p>
              )}
            </>
          )
        }
      >
        {signedOut && (
          // Not a redirect: it would throw away a text that is being edited.
          <Notice
            kind="error"
            title="Your session has ended"
            actions={
              <>
                <a href="/login" target="_blank" rel="noreferrer">
                  Sign in in a new tab
                </a>
                <button
                  type="button"
                  onClick={() => void client.invalidateQueries({ queryKey: keys.session })}
                >
                  I have signed in
                </button>
              </>
            }
          >
            What you typed is still on this page, but it cannot be saved until you sign in again.
          </Notice>
        )}
        {signOut.error && <Problem title="You could not be signed out" error={signOut.error} />}
        <Outlet />
      </Frame>
    </Permissions>
  );
}

function Who({ session: { user, name, role } }: { session: Session }) {
  if (!name) {
    return (
      <span className="who">
        {user === "local" ? "This computer" : "Signed in with an API key"}
      </span>
    );
  }
  return (
    <span className="who">
      <strong>{name}</strong>
      {role && <span className="sub">{roleName(role)}</span>}
    </span>
  );
}

/** The frame of every page. */
export function Frame({
  account,
  banner,
  children,
}: {
  account?: ReactNode;
  /** What to know about everything on the page. */
  banner: ReactNode;
  children: ReactNode;
}) {
  const main = useMainFocus();
  return (
    <div className="frame">
      <a className="skip" href="#content">
        Skip to the content
      </a>
      <Navigation account={account} />
      {banner && (
        <section className="simulated" aria-label="About this page">
          {banner}
        </section>
      )}
      <main id="content" tabIndex={-1} ref={main}>
        {children}
      </main>
    </div>
  );
}

/**
 * Moves the focus to the page when it changes, as a browser does with a new document. A page
 * that only replaces its address (the first save of a campaign) keeps the focus where it is.
 */
function useMainFocus() {
  const main = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const type = useNavigationType();
  const last = useRef(pathname);
  useEffect(() => {
    if (last.current === pathname) return;
    last.current = pathname;
    if (type !== NavigationType.Replace) main.current?.focus();
  }, [pathname, type]);
  return main;
}
