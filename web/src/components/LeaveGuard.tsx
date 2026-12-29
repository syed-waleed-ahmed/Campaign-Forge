import { useEffect } from "react";
import { useBlocker } from "react-router";
import { Confirm } from "./ui";

/** The state of a new address for the same page: nothing is left, so nothing is asked. */
export const SAME_PAGE = { samePage: true };

/** Asks before the page is left while it holds something that is not saved. */
export function LeaveGuard({ active, children }: { active: boolean; children: string }) {
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      active &&
      currentLocation.pathname !== nextLocation.pathname &&
      !(nextLocation.state as Partial<typeof SAME_PAGE> | null)?.samePage,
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
