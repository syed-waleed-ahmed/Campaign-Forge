import { Pencil, Plus, Trash2 } from "lucide-react";
import { type MouseEventHandler, type ReactNode, useState } from "react";
import type { Campaign } from "../../api/client";
import {
  type Source,
  type Sources as SourcesData,
  sourcesApi,
  useChangeSources,
  useSources,
} from "../../api/sources";
import { bytesOf, lengthOf } from "../../lib/limits";
import { useMay } from "../../lib/may";
import { dayText } from "../../lib/metrics";
import { useNews } from "../../lib/news";
import { useFormFocus } from "../../lib/opener";
import { count, list, number } from "../../lib/text";
import { Confirm, Loading, Problem } from "../ui";
import { NEW_SOURCE, type SourceDraft, SourceForm, draftOf, sameSource } from "./SourceForm";
import "./sources.css";

interface Props {
  /** One form at a time. The page keeps it, because it asks before something is lost. */
  draft: SourceDraft | null;
  onDraft: (draft: SourceDraft | null) => void;
  /** Gets the new revision of the campaign, which each change of a source raises. */
  follow: (revision: number) => void;
}

/** The texts that a person gives to the research of a campaign. */
export function Sources({ campaign, ...props }: Props & { campaign: Campaign | null }) {
  const { heading, news, tell } = useNews();
  return (
    <section className="given-sources panel" aria-labelledby="sources">
      <h2 id="sources" ref={heading} tabIndex={-1}>
        Sources
      </h2>
      {campaign ? (
        <Shelf campaign={campaign} tell={tell} {...props}>
          <p className="saveline" role="status">
            {news}
          </p>
        </Shelf>
      ) : (
        <p className="hint">Start with the brief. Then you can add sources here.</p>
      )}
    </section>
  );
}

function Shelf({
  campaign,
  tell,
  children,
  ...props
}: Props & { campaign: Campaign; tell: (news: string) => void; children: ReactNode }) {
  const sources = useSources(campaign);
  if (sources.data) {
    return (
      <>
        {children}
        <List campaign={campaign} data={sources.data} tell={tell} {...props} />
      </>
    );
  }
  if (sources.isPending) return <Loading what="the sources" />;
  return (
    <Problem
      title="The sources could not be loaded"
      error={sources.error}
      retry={() => void sources.refetch()}
    />
  );
}

function List({
  campaign,
  data,
  draft,
  onDraft,
  follow,
  tell,
}: Props & { campaign: Campaign; data: SourcesData; tell: (news: string) => void }) {
  const { sources, max_sources, read_by, read_limit, read_url_limit } = data;
  const mayEdit = useMay("edit");
  const open = useFormFocus<SourceDraft>(draft, onDraft);
  const [removing, setRemoving] = useState<Source | null>(null);
  const edited = sources.find((source) => source.id === draft?.source?.id);
  const dirty = draft !== null && !sameSource(draft);
  const unread = read_by.length === 0;
  const cut = sources.some((source) => source.read_characters < source.characters);
  const remove = useChangeSources(campaign, follow, (source: Source) =>
    sourcesApi.remove(campaign.id, source),
  );

  if (unread && sources.length === 0 && !draft) {
    return <p className="hint">This type of campaign reads no sources.</p>;
  }
  const form = draft && (
    <SourceForm
      key={draft.source?.id ?? "new"}
      campaign={campaign}
      draft={draft}
      current={edited ?? null}
      others={sources
        .filter((source) => source !== edited)
        .reduce((sum, source) => sum + bytesOf(source.text), 0)}
      readLimit={read_limit}
      follow={follow}
      onDraft={(next) => {
        onDraft(next);
        tell("");
      }}
      onSaved={(title) => {
        tell(`${title} is saved.`);
        onDraft(null);
      }}
      onClose={() => onDraft(null)}
    />
  );
  return (
    <>
      <p className="hint">
        {sources.length === 0
          ? `No sources yet. ${mayEdit ? "Add" : "An editor can add"} a customer interview, survey notes, a page of a competitor or a study, and the research uses it as evidence.`
          : about(
              read_by,
              campaign.run !== null,
              read_url_limit === 0 && sources.some((source) => source.url !== ""),
            )}
      </p>
      {remove.error && <Problem title="The source was not removed" error={remove.error} />}
      {sources.length > 0 && (
        <ul className="shelf">
          {sources.map((source) => (
            <li key={source.id}>
              {source === edited ? (
                form
              ) : (
                <Line
                  source={source}
                  unread={unread}
                  addressLimit={read_url_limit}
                  tools={
                    mayEdit && (
                      <Tools
                        source={source}
                        locked={dirty || remove.isPending}
                        onEdit={open(draftOf(source))}
                        onRemove={() => setRemoving(source)}
                      />
                    )
                  }
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {cut && !unread && (
        <p className="hint">
          A request has room for {number(read_limit)} bytes of all sources together, with their
          titles{read_url_limit > 0 && " and addresses"}: a character of English takes one byte,
          a character of Japanese three. Each source is read from its start. Short ones are read
          whole, and long ones share the rest.
        </p>
      )}
      {draft && !edited
        ? form
        : mayEdit &&
          !unread && (
            <div className="actions">
              <button
                type="button"
                id="add-source"
                disabled={dirty || sources.length >= max_sources}
                onClick={open(NEW_SOURCE)}
              >
                <Plus />
                Add a source
              </button>
              {sources.length >= max_sources && (
                <span className="hint">{max_sources} is the most. Remove one first.</span>
              )}
            </div>
          )}
      {removing && (
        <Confirm
          title={`Remove ${removing.title}?`}
          confirm="Remove it"
          cancel="Keep it"
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            setRemoving(null);
            remove.mutate(removing, { onSuccess: () => tell(`${removing.title} is removed.`) });
          }}
        >
          {campaign.run
            ? "The next run no longer reads it. Earlier runs keep their copy until you delete the campaign."
            : "Its text is deleted."}
        </Confirm>
      )}
    </>
  );
}

function about(readBy: string[], ran: boolean, noAddress: boolean): string {
  if (readBy.length === 0) return "This type of campaign reads no sources, so nothing uses these.";
  const readers = list(readBy.map((name) => name.toLowerCase()));
  const address = noAddress ? " These steps do not read the addresses." : "";
  const again = ran ? " After a change, the plan says which steps run again." : "";
  return `Read as evidence by: ${readers}.${address}${again}`;
}

function Line({
  source,
  unread,
  addressLimit,
  tools,
}: {
  source: Source;
  unread: boolean;
  /** How many characters of an address a step reads. 0: none. */
  addressLimit: number;
  /** For who can change it. Everybody else opens the words here, and not in the form. */
  tools: ReactNode;
}) {
  const { title, url, dated, characters, read_characters } = source;
  const cut = !unread && read_characters < characters;
  const cutAddress = !unread && addressLimit > 0 && lengthOf(url) > addressLimit;
  return (
    <>
      <div>
        <strong>{title}</strong>
        <p className={cut ? "sub caution" : "sub"}>
          {cut
            ? read_characters > 0
              ? `Only the first ${number(read_characters)} of ${count(characters, "character")} are read`
              : `None of its ${count(characters, "character")} are read: there is no room left`
            : `${count(characters, "character")}${unread ? "" : ", read whole"}`}
        </p>
        {(dated !== null || url !== "") && (
          <p className="sub">
            {dated && `From ${dayText(dated)}`}
            {dated && url && ", "}
            {url && (
              <a href={url} target="_blank" rel="noreferrer">
                {url}
              </a>
            )}
            {cutAddress &&
              `. Only the first ${number(addressLimit)} characters of the address are read`}
          </p>
        )}
        {!tools && (
          <details>
            <summary>
              Read it<span className="hidden">: {title}</span>
            </summary>
            <p className="words">{source.text}</p>
          </details>
        )}
      </div>
      {tools}
    </>
  );
}

function Tools({
  source: { id, title },
  locked,
  onEdit,
  onRemove,
}: {
  source: Source;
  locked: boolean;
  onEdit: MouseEventHandler;
  onRemove: () => void;
}) {
  return (
    <div className="actions">
      <button
        type="button"
        className="icon quiet"
        id={`edit-${id}`}
        title={`Edit ${title}`}
        disabled={locked}
        onClick={onEdit}
      >
        <Pencil />
        <span className="hidden">Edit {title}</span>
      </button>
      <button
        type="button"
        className="icon quiet"
        title={`Remove ${title}`}
        disabled={locked}
        onClick={onRemove}
      >
        <Trash2 />
        <span className="hidden">Remove {title}</span>
      </button>
    </div>
  );
}
