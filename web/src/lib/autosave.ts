import { useCallback, useEffect, useRef, useState } from "react";
import { isConflict } from "../api/client";

export type SaveState =
  | { status: "saved" | "waiting" | "saving" }
  | { status: "failed" | "conflict"; message: string };

interface Autosave<T> {
  state: SaveState;
  /** Save `value` soon. A later call replaces it. */
  change: (value: T) => void;
  /** Save what is waiting now. False if it could not be saved. */
  flush: () => Promise<boolean>;
}

/**
 * Saves a form while it is filled in: a moment after the last change, one request at a time,
 * and at once when the page is left. What could not be saved is kept and tried again with the
 * next change or `flush`.
 */
export function useAutosave<T>(save: (value: T) => Promise<unknown>, delay = 800): Autosave<T> {
  const [state, setState] = useState<SaveState>({ status: "saved" });
  const waiting = useRef<{ value: T } | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const running = useRef<Promise<boolean> | null>(null);
  const latestSave = useRef(save);
  useEffect(() => {
    latestSave.current = save;
  });

  const flush = useCallback(async (): Promise<boolean> => {
    window.clearTimeout(timer.current);
    // The request before this one decides which revision this one can use.
    while (running.current) if (!(await running.current)) return false;
    const next = waiting.current;
    if (!next) return true;
    waiting.current = null;
    setState({ status: "saving" });
    const request = latestSave.current(next.value).then(
      () => {
        running.current = null;
        setState({ status: waiting.current ? "waiting" : "saved" });
        return true;
      },
      (error: unknown) => {
        running.current = null;
        waiting.current ??= next;
        setState({
          status: isConflict(error) ? "conflict" : "failed",
          message: error instanceof Error ? error.message : String(error),
        });
        return false;
      },
    );
    running.current = request;
    return request;
  }, []);

  const change = useCallback(
    (value: T) => {
      waiting.current = { value };
      setState((current) => (current.status === "conflict" ? current : { status: "waiting" }));
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), delay);
    },
    [delay, flush],
  );

  useEffect(() => {
    const leave = () => void flush();
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, [flush]);

  return { state, change, flush };
}
