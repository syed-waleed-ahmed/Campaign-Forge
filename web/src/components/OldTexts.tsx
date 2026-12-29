import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { ApiError } from "../api/client";
import { type Fact, type OldText, factsApi, useRefresh } from "../api/facts";
import { count, fieldLabel } from "../lib/text";
import { Problem } from "./ui";

interface Failure {
  text: OldText;
  error: ApiError;
}

/** Texts that have an older value of a fact, with a way to put the new one in its place. */
export function OldTexts({
  campaign,
  facts,
  tell,
}: {
  campaign: string;
  facts: Fact[];
  tell: (news: string) => void;
}) {
  return (
    <section className="oldtexts" aria-labelledby="old-texts">
      <h2 id="old-texts">Texts with an older value</h2>
      <p className="hint">
        Replacing makes a new version of the text, which you approve again. No model is called.
      </p>
      {facts.map((fact) => (
        <FactTexts key={fact.id} campaign={campaign} fact={fact} tell={tell} />
      ))}
    </section>
  );
}

const canReplace = (text: OldText) => text.places.some((place) => place.replacement !== null);

function FactTexts({
  campaign,
  fact,
  tell,
}: {
  campaign: string;
  fact: Fact;
  tell: (news: string) => void;
}) {
  const refresh = useRefresh(campaign);
  const replace = useMutation({
    mutationFn: async (texts: OldText[]) => {
      const failures: Failure[] = [];
      for (const text of texts) {
        try {
          await factsApi.replace(campaign, fact, text);
        } catch (error) {
          // One text that was edited meanwhile does not stop the others.
          if (!(error instanceof ApiError) || ![409, 422].includes(error.status)) throw error;
          failures.push({ text, error });
        }
      }
      return failures;
    },
    onSuccess: (failures, texts) => {
      const done = texts.length - failures.length;
      if (done > 0) tell(`${count(done, "text says", "texts say")} ${fact.value} now.`);
    },
    onSettled: refresh,
  });
  const replaceable = fact.old_texts.filter(canReplace);
  return (
    <section aria-labelledby={`old-${fact.id}`}>
      <div className="heading">
        <h3 id={`old-${fact.id}`}>
          {fact.label} is now {fact.value}
        </h3>
        {replaceable.length > 1 && (
          <button
            type="button"
            className="primary"
            disabled={replace.isPending}
            onClick={() => replace.mutate(replaceable)}
          >
            Replace in {replaceable.length} texts
          </button>
        )}
      </div>
      {replace.error && <Problem title="Not every text was changed" error={replace.error} />}
      {replace.data?.map(({ text, error }) => (
        <Problem key={text.content_id} title={`${text.title} was not changed`} error={error} />
      ))}
      <ul>
        {fact.old_texts.map((text) => (
          <li key={text.content_id}>
            <div>
              <Link to={`/campaigns/${campaign}/content/${text.content_id}`}>{text.title}</Link>{" "}
              <span className="sub">Version {text.version}</span>
              <ul>
                {text.places.map((place, number) => (
                  <li key={number}>
                    <span className="sub">{fieldLabel(place.path)}</span>
                    <p>
                      {place.before}
                      {place.replacement === null ? (
                        <mark>{place.quote}</mark>
                      ) : (
                        <>
                          <del>{place.quote}</del> <ins>{place.replacement}</ins>
                        </>
                      )}
                      {place.after}
                    </p>
                    {place.replacement === null && (
                      <span className="sub caution">Change this one by hand.</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
            {canReplace(text) && (
              <button
                type="button"
                disabled={replace.isPending}
                onClick={() => replace.mutate([text])}
              >
                Replace <span className="hidden">in {text.title}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
