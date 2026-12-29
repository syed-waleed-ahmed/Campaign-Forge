import { useEffect, useRef, useState } from "react";

/**
 * What has just happened, for a line with `role="status"`. If the button that did it is gone,
 * the focus goes to the heading and not back to the top of the page. The button can be there a
 * moment longer than the news, for example until the address has changed.
 */
export function useNews() {
  const heading = useRef<HTMLHeadingElement>(null);
  const [news, tell] = useState("");
  /** What had the focus when the news came, until it is clear whether it stays. */
  const from = useRef<Element | null>(null);
  useEffect(() => {
    from.current = news ? document.activeElement : null;
  }, [news]);
  // After every render, because a later one can take the button away.
  useEffect(() => {
    const { activeElement, body } = document;
    if (!from.current) return;
    if (from.current !== body && from.current.isConnected) {
      if (activeElement !== from.current) from.current = null; // The person has moved on.
      return;
    }
    if (activeElement === body) heading.current?.focus();
    from.current = null;
  });
  return { heading, news, tell };
}
