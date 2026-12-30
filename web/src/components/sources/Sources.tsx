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
  const { sources, max_sources, read_by, read_limit } = data;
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
        .reduce((sum, source) => sum + source.characters, 0)}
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
          ? "No sources yet. Add a customer interview, survey notes, a page of a competitor or a study, and the research uses it as evidence."
          : about(read_by, campaign.run !== null)}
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
                  locked={dirty || remove.isPending}
                  onEdit={open(draftOf(source))}
                  onRemove={() => setRemoving(source)}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {cut && !unread && (
        <p className="hint">
          {count(read_limit, "character")} of all sources together are read, from the start of each
          one. Short sources are read whole, and long ones share the rest.
        </p>
      )}
      {draft && !edited
        ? form
        : !unread && (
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

function about(readBy: string[], ran: boolean): string {
  if (readBy.length === 0) return "This type of campaign reads no sources, so nothing uses these.";
  const readers = list(readBy.map((name) => name.toLowerCase()));
  const again = ran ? " After a change, the plan says which steps run again." : "";
  return `Read as evidence by: ${readers}.${again}`;
}

function Line({
  source,
  unread,
  locked,
  onEdit,
  onRemove,
}: {
  source: Source;
  unread: boolean;
  locked: boolean;
  onEdit: MouseEventHandler;
  onRemove: () => void;
}) {
  const { title, url, dated, characters, read_characters } = source;
  const cut = !unread && read_characters < characters;
  return (
    <>
      <div>
        <strong>{title}</strong>
        <p className={cut ? "sub caution" : "sub"}>
          {cut
            ? `Only the first ${number(read_characters)} of ${count(characters, "character")} are read`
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
          </p>
        )}
      </div>
      <div className="actions">
        <button
          type="button"
          className="icon quiet"
          id={`edit-${source.id}`}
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
    </>
  );
}
