import { useEffect } from "react";
import { useBlocker } from "react-router";
import { Confirm } from "./ui";

/** Asks before the page is left while it holds something that is not saved. */
export function LeaveGuard({ active, children }: { active: boolean; children: string }) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      active && currentLocation.pathname !== nextLocation.pathname,
  );
  useEffect(() => {
    if (!active) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [active]);
  if (blocker.state !== "blocked") return null;
  return (
    <Confirm
      title="Leave without saving?"
      confirm="Leave and drop them"
      cancel="Stay"
      onCancel={() => blocker.reset()}
      onConfirm={() => blocker.proceed()}
    >
      {children}
    </Confirm>
  );
}
