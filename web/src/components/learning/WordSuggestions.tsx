import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Brand } from "../../api/brands";
import { type Suggestion, useAnswer, useSuggestions } from "../../api/learning";
import { count } from "../../lib/text";
import { Loading, Problem } from "../ui";
import "./learning.css";

/**
 * Words that people keep taking out of the texts of a brand. They decide what follows.
 * `unsaved`: the form of the brand has changes, and a banned word would be a conflict with them.
 */
export function WordSuggestions({ brand, unsaved }: { brand: Brand; unsaved: boolean }) {
  const suggestions = useSuggestions(brand.id);
  const answer = useAnswer(brand.id);
  const heading = useRef<HTMLHeadingElement>(null);
  const [news, setNews] = useState("");
  const view = suggestions.data;

  useEffect(() => {
    // The button that had the focus is gone.
    if (news) heading.current?.focus();
  }, [news]);

  const decide = (term: string, decision: "accept" | "reject") => {
    setNews("");
    answer.mutate(
      { term, decision },
      {
        onSuccess: () =>
          setNews(
            decision === "accept"
              ? `"${term}" is a banned word of this brand now.`
              : `"${term}" will not be suggested again.`,
          ),
      },
    );
  };

  return (
    <section className="learning" aria-labelledby="suggested-words">
      <h2 id="suggested-words" ref={heading} tabIndex={-1}>
        Suggested banned words
      </h2>
      {suggestions.isPending && <Loading what="suggestions" />}
      {suggestions.error && (
        <Problem
          title="The suggestions could not be loaded"
          error={suggestions.error}
          retry={() => void suggestions.refetch()}
        />
      )}
      {answer.error && <Problem title="Nothing was changed" error={answer.error} />}
      <p role="status" className={news ? undefined : "hidden"}>
        {news}
      </p>
      {view && view.suggestions.length === 0 && (
        <p>
          {view.edited < view.needed
            ? `Not enough yet: you removed words from ${view.edited} of ${view.needed} texts.`
            : "There is nothing to suggest now."}
        </p>
      )}
      {view && view.suggestions.length > 0 && (
        <>
          <p className="hint">
            You removed these words from most of the texts that had them. If you ban a word, new
            texts of this brand do not use it.
          </p>
          <p id="after-a-ban">
            {unsaved
              ? "Save your changes to the brand before you ban a word."
              : `Banning a word changes the brand. The texts that its ` +
                `${count(brand.campaigns, "campaign has", "campaigns have")} now are outdated ` +
                "then, also the approved ones, until you generate or approve them again."}
          </p>
          <ul className="suggestions">
            {view.suggestions.map((found) => (
              <li key={found.term}>
                <Evidence found={found} />
                <div className="actions">
                  <button
                    type="button"
                    disabled={answer.isPending || unsaved}
                    aria-label={`Ban "${found.term}"`}
                    aria-describedby="after-a-ban"
                    onClick={() => decide(found.term, "accept")}
                  >
                    Ban
                  </button>
                  <button
                    type="button"
                    disabled={answer.isPending}
                    aria-label={`Reject "${found.term}"`}
                    onClick={() => decide(found.term, "reject")}
                  >
                    Reject
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Evidence({ found }: { found: Suggestion }) {
  return (
    <div>
      <strong>{found.term}</strong>
      <p className="sub">
        Removed from {found.texts} of {count(found.seen_in, "text")} in{" "}
        {count(found.campaigns, "campaign")}
      </p>
      <details>
        <summary>Show where</summary>
        <ul>
          {found.examples.map((example) => (
            <li key={`${example.content_id} ${example.version}`}>
              <Link
                to={`/campaigns/${example.campaign_id}/content/${example.content_id}?compare=${example.version}`}
              >
                {example.campaign}: {example.title}
              </Link>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}
