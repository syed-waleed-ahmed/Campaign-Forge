import { type MouseEvent, useEffect, useRef } from "react";

/** Opens a form from a button, and goes back to that button when the form is closed. */
export function useFormFocus<T>(draft: T | null, setDraft: (draft: T) => void) {
  const opener = useRef("");
  useEffect(() => {
    if (draft === null && document.activeElement === document.body) {
      document.getElementById(opener.current)?.focus();
    }
  }, [draft]);
  return (next: T) => (event: MouseEvent) => {
    opener.current = event.currentTarget.id;
    setDraft(next);
  };
}
