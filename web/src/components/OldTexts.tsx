import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router";
import { ApiError, type Campaign } from "../api/client";
import { type Fact, type OldValue, factsApi, useRefresh } from "../api/facts";
import { useStoreCampaign } from "../api/queries";
import { labelIn } from "../lib/forms";
import { useMay } from "../lib/may";
import { addressOf } from "../lib/places";
import { BRIEF_LABELS, capital, count, list } from "../lib/text";
import { Problem } from "./ui";

/** A text that has an older value of a fact, or the brief. */
interface Old {
  id: string;
  title: string;
  /** What it is called in a sentence. */
  name: string;
  places: OldValue[];
  /** The page for a place in it. */
  address: (place?: string) => string;
  label: (place: string) => string;
  version: number | null;
  replace: () => Promise<unknown>;
}

interface Failure {
  old: Old;
  error: ApiError;
}

/** What still has an older value of a fact, with a way to put the new one in its place. */
export function OldTexts({
  campaign,
  facts,
  tell,
}: {
  campaign: Campaign;
  facts: Fact[];
  tell: (news: string) => void;
}) {
  const mayEdit = useMay("edit");
  return (
    <section className="oldtexts" aria-labelledby="old-texts">
      <h2 id="old-texts">Texts with an older value</h2>
      {mayEdit && facts.some((fact) => fact.old_texts.length > 0) && (
        <p className="hint">
          Replacing makes a new version of the text, which you approve again. No model is called.
        </p>
      )}
      {facts.map((fact) => (
        <FactTexts key={fact.id} campaign={campaign} fact={fact} tell={tell} />
      ))}
    </section>
  );
}

/** "the brief and 2 texts" */
function holders(brief: boolean, texts: number): string {
  return list([...(brief ? ["the brief"] : []), ...(texts > 0 ? [count(texts, "text")] : [])]);
}

/** "The brief and 2 texts have", with the verb that fits. */
export function holding(brief: boolean, texts: number, one: string, many: string): string {
  return `${capital(holders(brief, texts))} ${Number(brief) + texts === 1 ? one : many}`;
}

const BRIEF = "brief";
const canReplace = ({ places }: Old) => places.some((place) => place.replacement !== null);
const isBrief = ({ id }: Old) => id === BRIEF;
const texts = (all: Old[]) => all.filter((old) => !isBrief(old)).length;

function useOld(campaign: Campaign, fact: Fact): Old[] {
  const store = useStoreCampaign();
  const found: Old[] = fact.old_texts.map((text) => ({
    id: text.content_id,
    title: text.title,
    name: text.title,
    places: text.places,
    address: (place) => addressOf(campaign.id, text.content_id, place),
    label: (place) => labelIn(campaign, text.content_id, place),
    version: text.version,
    replace: () => factsApi.replace(campaign.id, fact, text),
  }));
  const brief = fact.old_brief;
  if (!brief) return found;
  // First, because a new run reads it and would bring the older value back.
  return [
    {
      id: BRIEF,
      title: "Brief",
      name: "The brief",
      places: brief.places,
      address: () => `/campaigns/${campaign.id}/brief`,
      // One of several, such as `key_messages.0`, has the label of the field.
      label: (place) => BRIEF_LABELS[place.replace(/\..*/, "") as keyof typeof BRIEF_LABELS],
      version: null,
      replace: async () => store(await factsApi.replaceInBrief(campaign.id, fact, brief)),
    },
    ...found,
  ];
}

function FactTexts({
  campaign,
  fact,
  tell,
}: {
  campaign: Campaign;
  fact: Fact;
  tell: (news: string) => void;
}) {
  const refresh = useRefresh(campaign.id);
  const all = useOld(campaign, fact);
  const mayEdit = useMay("edit");
  const replace = useMutation({
    mutationFn: async (chosen: Old[]) => {
      const failures: Failure[] = [];
      for (const old of chosen) {
        try {
          await old.replace();
        } catch (error) {
          // One text that was edited meanwhile does not stop the others.
          if (!(error instanceof ApiError) || ![409, 422].includes(error.status)) throw error;
          failures.push({ old, error });
        }
      }
      return failures;
    },
    onSuccess: (failures, chosen) => {
      const done = chosen.filter((old) => !failures.some((failure) => failure.old === old));
      if (done.length === 0) return;
      tell(`${holding(done.some(isBrief), texts(done), "says", "say")} ${fact.value} now.`);
    },
    onSettled: refresh,
  });
  const replaceable = all.filter(canReplace);
  return (
    <section aria-labelledby={`old-${fact.id}`}>
      <div className="heading">
        <h3 id={`old-${fact.id}`}>
          {fact.label} is now {fact.value}
        </h3>
        {mayEdit && replaceable.length > 1 && (
          <button
            type="button"
            className="primary"
            disabled={replace.isPending}
            onClick={() => replace.mutate(replaceable)}
          >
            Replace in {holders(replaceable.some(isBrief), texts(replaceable))}
          </button>
        )}
      </div>
      {replace.error && <Problem title="Not every text was changed" error={replace.error} />}
      {replace.data?.map(({ old, error }) => (
        <Problem key={old.id} title={`${old.name} was not changed`} error={error} />
      ))}
      <ul>
        {all.map((old) => (
          <li key={old.id}>
            <div>
              <Link to={old.address()}>{old.title}</Link>{" "}
              {old.version !== null && <span className="sub">Version {old.version}</span>}
              {isBrief(old) && campaign.content.length > 0 && (
                <p className="sub">
                  Texts that depend on it then answer an older brief. Approve them again if they
                  still fit.
                </p>
              )}
              <ul>
                {old.places.map((place, number) => (
                  <li key={number}>
                    <Link className="sub" to={old.address(place.path)}>
                      {old.label(place.path)}
                    </Link>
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
            {mayEdit && canReplace(old) && (
              <button
                type="button"
                disabled={replace.isPending}
                onClick={() => replace.mutate([old])}
              >
                Replace{" "}
                <span className="hidden">in {isBrief(old) ? "the brief" : old.title}</span>
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
