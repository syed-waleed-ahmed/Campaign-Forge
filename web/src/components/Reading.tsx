import { useEffect, useRef } from "react";
import "./Reading.css";

/** A text that the server rendered from Markdown. It lets no markup of the text through. */
export function Reading({ html }: { html: string }) {
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    // On a small screen a wide table scrolls by itself, so the keyboard has to reach it.
    const update = () => {
      for (const table of article.current?.querySelectorAll("table") ?? []) {
        if (table.scrollWidth > table.clientWidth) table.tabIndex = 0;
        else table.removeAttribute("tabindex");
      }
    };
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [html]);
  return <article ref={article} className="reading" dangerouslySetInnerHTML={{ __html: html }} />;
}
