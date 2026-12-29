import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useId } from "react";
import { type Content, type ContentSummary, type OptionsOffer, api, isConflict } from "../../api/client";
import { keys } from "../../api/queries";
import { capital, list, words } from "../../lib/text";
import { Change } from "../CompareView";
import { Problem, Tag } from "../ui";

/** What the model wrote and nobody has decided about yet: options, or a change that came late. */
export function Offer({
  campaign,
  item,
  offer,
  label,
  lang,
  blocked,
  store,
  tell,
}: {
  campaign: string;
  item: ContentSummary;
  offer: OptionsOffer;
  label: (place: string) => string;
  /** The language of the text as it is now. */
  lang: string | undefined;
  /** The text has changes that are not saved. */
  blocked: boolean;
  store: (content: Content) => void;
  tell: (news: string) => void;
}) {
  const client = useQueryClient();
  const newest = item.version;
  const heading = useId();
  const refresh = () => void client.invalidateQueries({ queryKey: keys.campaign(campaign) });
  const pick = useMutation({
    mutationFn: (option: number) =>
      api.pickOption(campaign, item.id, offer.id, { base_version: newest, option }),
    onSuccess: (content) => {
      store(content);
      tell(`Saved as version ${content.version.number}.`);
    },
    onError: (error) => isConflict(error) && refresh(),
  });
  const drop = useMutation({
    mutationFn: () => api.dismissOptions(campaign, item.id, offer.id),
    onSuccess: () => {
      refresh();
      tell("Dropped. The text stays as it is.");
    },
  });
  const busy = pick.isPending || drop.isPending;
  const gone = offer.now === null;
  const late = offer.origin === "refined";
  const part = offer.part ? label(offer.part) : "The whole text";
  const readers = !FOR_THE_TEAM.includes(offer.part.split(".").at(-1) ?? "");

  return (
    <section className="offer" aria-labelledby={heading}>
      <h3 id={heading}>
        {late ? `Not added yet: your change to ${inSentence(part)}` : `Options for ${inSentence(part)}`}{" "}
        {offer.simulated && <Tag>Simulated</Tag>}
      </h3>
      {offer.instruction && (
        <p className="hint">
          You asked: <q>{offer.instruction}</q>
        </p>
      )}
      {gone && <p>This part is not in the text any more.</p>}
      {late && !gone && (
        <>
          <p>
            It was written from version {offer.version}, and the text was edited since.{" "}
            {offer.part
              ? offer.changed
                ? "That edit was in the same part, so adding the change replaces it."
                : "The edit was somewhere else, so adding the change keeps it."
              : "The change is a whole new text, so adding it replaces the edit."}{" "}
            This is what it would change in version {newest}:
          </p>
          <ul className="changes">
            {(offer.changes ?? []).map((change) => (
              <Change key={`${change.path} ${change.change}`} kind={item.kind} change={change} />
            ))}
          </ul>
        </>
      )}
      {!late && !gone && (
        <>
          <ol className="options">
            <li>
              <span className="sub">{offer.changed ? "Now, after your edit" : "Now"}</span>
              <Value value={offer.now} lang={readers ? lang : undefined} />
            </li>
            {offer.options.map((option, index) => (
              <li key={index}>
                <span className="sub">Option {index + 1}</span>
                <Value value={option} lang={(readers && offer.language) || undefined} />
                <button type="button" disabled={busy || blocked} onClick={() => pick.mutate(index)}>
                  Use option {index + 1}
                </button>
              </li>
            ))}
          </ol>
          {offer.options.length < offer.asked && <TooFew offer={offer} />}
        </>
      )}
      {blocked && !gone && <p className="hint">Save or drop your changes to the text first.</p>}
      {pick.error && <Problem title="The text was not changed" error={pick.error} />}
      {drop.error && <Problem title="This could not be dropped" error={drop.error} />}
      <div className="actions">
        {late && !gone && (
          <button
            type="button"
            className="primary"
            disabled={busy || blocked}
            onClick={() => pick.mutate(0)}
          >
            Add it as version {newest + 1}
          </button>
        )}
        <button type="button" disabled={busy} onClick={() => drop.mutate()}>
          {late ? "Drop it" : "Keep the text as it is"}
        </button>
      </div>
    </section>
  );
}

/** The fields that only the team reads. They are in English in every text. */
const FOR_THE_TEAM = ["name", "purpose", "source", "visual_idea"];

/** A text, or an item with its fields. The model wrote it, so it is only ever shown as text. */
function Value({ value, lang }: { value: unknown; lang: string | undefined }): ReactNode {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return (
      <p className="value" lang={lang}>
        {plain(value)}
      </p>
    );
  }
  return (
    <dl className="value">
      {Object.entries(value).map(([name, field]) => (
        <div key={name}>
          <dt>{capital(words(name))}</dt>
          <dd lang={FOR_THE_TEAM.includes(name) ? undefined : lang}>{plain(field)}</dd>
        </div>
      ))}
    </dl>
  );
}

function plain(value: unknown): string {
  if (value === null || value === undefined || value === "") return "(empty)";
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(plain).join(", ");
  return typeof value === "object"
    ? Object.values(value).map(plain).join(", ")
    : JSON.stringify(value);
}

/** Why there are fewer options than asked for. With enough of them, what was left out is no news. */
function TooFew({ offer }: { offer: OptionsOffer }) {
  const { same, limit, banned } = offer.dropped;
  const all = same + limit + banned;
  const reasons = [
    same > 0 && `${same} ${same === 1 ? "was" : "were"} already in the text or the same as another option`,
    limit > 0 && `${limit} broke a limit or a rule of this text`,
    banned > 0 && `${banned} used words that the brand or the brief rules out`,
  ].filter((reason) => typeof reason === "string");
  return (
    <p className="hint">
      You asked for {offer.asked} options and got {offer.options.length}. The model wrote{" "}
      {all === 0
        ? "no more."
        : `${all} more, which ${all === 1 ? "was" : "were"} left out: ${list(reasons)}.`}
    </p>
  );
}

function inSentence(part: string): string {
  return part.charAt(0).toLowerCase() + part.slice(1);
}
