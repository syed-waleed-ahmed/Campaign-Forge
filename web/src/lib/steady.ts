import { flushSync } from "react-dom";

/**
 * Changes the page without moving the field that has the focus. Something that appears above it
 * would push it away from under the eyes of the person who types in it.
 */
export function steady(change: () => void): void {
  const field = document.activeElement;
  const top = () => (field && field !== document.body ? field.getBoundingClientRect().top : 0);
  const before = top();
  flushSync(change);
  const moved = top() - before;
  if (moved !== 0) window.scrollBy(0, moved);
}
