import { useEffect, useRef, useState } from "react";

/**
 * What has just happened, for a line with `role="status"`. If the button that did it is gone,
 * the focus goes to the heading and not back to the top of the page.
 */
export function useNews() {
  const heading = useRef<HTMLHeadingElement>(null);
  const [news, tell] = useState("");
  useEffect(() => {
    if (news && document.activeElement === document.body) heading.current?.focus();
  }, [news]);
  return { heading, news, tell };
}
