import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import {
  ApiError,
  type Campaign,
  type Content,
  type ContentSummary,
  api,
  isConflict,
} from "../api/client";
import { keys, useComparison, useContent, useVersions } from "../api/queries";
import { ComparePicker, CompareView } from "../components/CompareView";
import { EmailEditor } from "../components/EmailEditor";
import { LeaveGuard } from "../components/LeaveGuard";
import { Notes } from "../components/Notes";
import { Refine } from "../components/refine/Refine";
import { Confirm, Field, Loading, Notice, Problem, Tag, focusProblem } from "../components/ui";
import { Versions } from "../components/Versions";
import {
  type EmailSequence,
  type Problems,
  findProblems,
  readProblems,
  withoutProblem,
} from "../lib/emails";
import { count, fieldLabel, moment, originLabel } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";

/** The kind that has an editor. */
const EDITABLE = "content.email_sequence@1";
const NOTE_LIMIT = 500;

export function ContentPage() {
  const campaign = useCurrentCampaign();
  const { itemId } = useParams();
  const item = campaign.content.find((candidate) => candidate.id === itemId);
  if (!item) {
    return (
      <Notice
        kind="warning"
        title="This text does not exist"
        actions={<Link to={`/campaigns/${campaign.id}/content`}>All texts of this campaign</Link>}
      />
    );
  }
  return <Workspace key={item.id} campaign={campaign} item={item} />;
}

/** A changed text that is not saved yet, and the version it started from. */
interface Draft {
  base: number;
  data: EmailSequence;
}

function Workspace({ campaign, item }: { campaign: Campaign; item: ContentSummary }) {
  const [search, setSearch] = useSearchParams();
  const newest = item.version;
  const version = versionIn(search, "version", newest);
  const compared = versionIn(search, "compare", newest);
  const [draft, setDraft] = useState<Draft | null>(null);
  const outrun = draft !== null && draft.base < newest;
  const shown = version ?? newest;

  const content = useContent(campaign.id, item.id, shown);
  const versions = useVersions(campaign.id, item.id, newest);
  const store = useStoreContent(campaign.id);
  const { heading, news, tell } = useNews();
  const restore = useMutation({
    mutationFn: (number: number) => api.restore(campaign.id, item.id, number, newest),
    onSuccess: (restored, number) => {
      store(restored);
      setSearch({});
      tell(`Version ${number} is restored as version ${restored.version.number}.`);
    },
  });

  // The newest version is for editing. While a draft of an older one is open, it is for reading.
  const reading = version !== null && (version !== newest || outrun);
  const editing = item.kind === EDITABLE && !reading;

  let text = <Loading what="the text" />;
  if (content.error) {
    text = (
      <Problem
        title="The text could not be loaded"
        error={content.error}
        retry={() => void content.refetch()}
      />
    );
  } else if (content.data) {
    text = editing ? (
      <EmailWorkspace
        campaign={campaign.id}
        item={item}
        saved={content.data}
        draft={draft}
        setDraft={setDraft}
        store={store}
        tell={tell}
      />
    ) : (
      <>
        {version !== null && version !== newest && (
          <Notice
            title={`You are reading version ${version} of ${newest}`}
            actions={
              <>
                <button
                  type="button"
                  disabled={restore.isPending || draft !== null}
                  onClick={() => restore.mutate(version)}
                >
                  Restore this version
                </button>
                <Link to="?">Back to the newest</Link>
              </>
            }
          >
            {draft
              ? "You have changes that are not saved. Save or drop them before you restore."
              : `Restoring makes a copy of it version ${newest + 1}. Nothing is lost.`}
          </Notice>
        )}
        {outrun && version === newest && (
          <p>
            <Link to="?">Back to your changes</Link>
          </p>
        )}
        {restore.error && <Problem title="The version was not restored" error={restore.error} />}
        {/* The server renders Markdown and lets no markup of the text through. */}
        <article
          className="reading"
          aria-busy={content.isPlaceholderData}
          dangerouslySetInnerHTML={{ __html: content.data.html }}
        />
        {item.kind !== EDITABLE && version === null && (
          <p className="hint">Only emails can be edited here so far.</p>
        )}
      </>
    );
  }

  return (
    <>
      <div className="heading">
        <h2 ref={heading} tabIndex={-1}>
          {item.title} {item.outdated && <Tag kind="warning">Older brief</Tag>}{" "}
          {item.simulated && <Tag>Simulated</Tag>}
        </h2>
        <Link to={`/campaigns/${campaign.id}/content`}>All texts</Link>
      </div>
      <p className="hidden" role="status">
        {news}
      </p>
      <div className="workspace">
        <div>
          {compared === null && !reading && content.data && (
            <Refine
              campaign={campaign}
              item={item}
              data={content.data.data}
              blocked={draft !== null}
              store={store}
              tell={tell}
            />
          )}
          {compared === null ? (
            text
          ) : (
            <Compare
              campaign={campaign.id}
              item={item.id}
              old={compared}
              newer={shown}
              versions={versions.data ?? []}
              onChange={(old, newer) =>
                setSearch({ compare: String(old), version: String(newer) }, { replace: true })
              }
            />
          )}
        </div>
        <div className="aside">
          {compared === null && content.data && <Notes notes={content.data.notes} />}
          {versions.data && <Versions versions={versions.data} shown={shown} />}
          {versions.error && (
            <Problem
              title="The versions could not be loaded"
              error={versions.error}
              retry={() => void versions.refetch()}
            />
          )}
        </div>
      </div>
      <LeaveGuard active={draft !== null}>
        {`Your changes to the ${item.title.toLowerCase()} are not saved.`}
      </LeaveGuard>
    </>
  );
}

/**
 * Says what has just happened to someone who does not see it. If the button that did it is
 * gone, the focus goes to the heading and not back to the top of the page.
 */
function useNews() {
  const heading = useRef<HTMLHeadingElement>(null);
  const [news, tell] = useState("");
  useEffect(() => {
    if (news && document.activeElement === document.body) heading.current?.focus();
  }, [news]);
  return { heading, news, tell };
}

/** The number of a version in the address, if there is such a version. */
function versionIn(search: URLSearchParams, name: string, newest: number): number | null {
  const number = Number(search.get(name));
  return Number.isInteger(number) && number >= 1 && number <= newest ? number : null;
}

/** Puts a new version where every page finds it, and asks the server for the rest. */
function useStoreContent(campaign: string) {
  const client = useQueryClient();
  return (content: Content) => {
    const { number, origin, simulated, created_at } = content.version;
    client.setQueryData(keys.content(campaign, content.id, number), content);
    client.setQueryData<Campaign>(
      keys.campaign(campaign),
      (current) =>
        current && {
          ...current,
          content: current.content.map((item) =>
            item.id === content.id
              ? {
                  ...item,
                  version: number,
                  origin,
                  simulated,
                  outdated: content.outdated,
                  updated_at: created_at,
                }
              : item,
          ),
        },
    );
    void client.invalidateQueries({ queryKey: keys.campaign(campaign) });
    void client.invalidateQueries({ queryKey: keys.campaigns });
  };
}

function Compare({
  campaign,
  item,
  old,
  newer,
  versions,
  onChange,
}: {
  campaign: string;
  item: string;
  old: number;
  newer: number;
  versions: Content["version"][];
  onChange: (old: number, newer: number) => void;
}) {
  const comparison = useComparison(campaign, item, old, newer);
  return (
    <section className="comparison" aria-labelledby="compare">
      <div className="heading">
        <h3 id="compare">Compare versions</h3>
        <Link to="?">Close</Link>
      </div>
      <ComparePicker versions={versions} old={old} newer={newer} onChange={onChange} />
      {comparison.isPending && <Loading what="the comparison" />}
      {comparison.error && (
        <Problem
          title="The versions could not be compared"
          error={comparison.error}
          retry={() => void comparison.refetch()}
        />
      )}
      {comparison.data && <CompareView comparison={comparison.data} />}
    </section>
  );
}

function EmailWorkspace({
  campaign,
  item,
  saved,
  draft,
  setDraft,
  store,
  tell,
}: {
  campaign: string;
  item: ContentSummary;
  saved: Content;
  draft: Draft | null;
  setDraft: (draft: Draft | null | ((current: Draft | null) => Draft | null)) => void;
  store: (content: Content) => void;
  tell: (news: string) => void;
}) {
  const client = useQueryClient();
  const form = useRef<HTMLFormElement>(null);
  const [note, setNote] = useState("");
  const [refused, setRefused] = useState<Problems>({});
  const [dropping, setDropping] = useState(false);
  // The contract of this kind, which the server checked when it stored the text.
  const data = draft?.data ?? (saved.data as EmailSequence);
  const newest = item.version;
  const outrun = draft !== null && draft.base < newest;
  const found = draft ? findProblems(draft.data, saved.limits) : {};
  const problems = { ...refused, ...found };

  const save = useMutation({
    mutationFn: ({ base, data }: Draft) =>
      api.edit(campaign, item.id, { base_version: base, data, note: note.trim() }),
    onSuccess: (content, sent) => {
      store(content);
      tell(`Saved as version ${content.version.number}.`);
      setNote("");
      setRefused({});
      // What was typed while the request was on its way is a change to the new version.
      setDraft((current) =>
        current && current.data !== sent.data
          ? { base: content.version.number, data: current.data }
          : null,
      );
    },
    onError: (error) => {
      if (isConflict(error)) void client.invalidateQueries({ queryKey: keys.campaign(campaign) });
      else if (error instanceof ApiError) setRefused(readProblems(error.details));
    },
  });

  useEffect(() => {
    if (save.isError) focusProblem(form.current);
  }, [save.isError]);

  const submit = (base: number) => {
    if (!draft || save.isPending) return;
    if (Object.keys(found).length > 0 || note.length > NOTE_LIMIT) focusProblem(form.current);
    else save.mutate({ base, data: draft.data });
  };
  const shortcut = (event: KeyboardEvent) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
      event.preventDefault();
      if (!outrun) submit(newest);
    }
  };
  const drop = () => {
    setDropping(false);
    setDraft(null);
    setRefused({});
    save.reset();
    tell("Your changes are dropped.");
  };

  const places = Object.keys(problems);
  return (
    <form
      ref={form}
      onKeyDown={shortcut}
      onSubmit={(event) => {
        event.preventDefault();
        if (!outrun) submit(newest);
      }}
      noValidate
    >
      <p className="hint">
        Version {saved.version.number}. {originLabel(saved.version)}, {moment(saved.version.created_at)}.
      </p>
      {outrun && (
        <Notice
          kind="error"
          title={`Version ${newest} was saved after you started`}
          actions={
            <>
              <button type="button" disabled={save.isPending} onClick={() => submit(newest)}>
                Save mine as version {newest + 1}
              </button>
              <button type="button" onClick={() => setDropping(true)}>
                Drop mine
              </button>
              <Link to={`?version=${newest}`}>Read version {newest}</Link>
            </>
          }
        >
          You changed version {draft.base}. If you save yours, version {newest} stays in the list of
          versions.
        </Notice>
      )}
      {save.error && !isConflict(save.error) && (
        <Notice kind="error" title="The text was not saved">
          {save.error.message}
        </Notice>
      )}
      <EmailEditor
        value={data}
        limits={saved.limits}
        problems={problems}
        onChange={(value, place) => {
          setRefused((current) => withoutProblem(current, place));
          tell("");
          // The version on the page: a newer one may be known already, but not loaded yet.
          const base = draft?.base ?? saved.version.number;
          const undone = base === newest && JSON.stringify(value) === JSON.stringify(saved.data);
          setDraft(undone ? null : { base, data: value });
        }}
      />
      {draft && (
        <div className="savebar" role="region" aria-label="Unsaved changes">
          {places.length > 0 && (
            <div className="error">
              {count(places.length, "field needs", "fields need")} a change:{" "}
              {places
                .map((place) => (place ? fieldLabel(place) : problems[place]))
                .slice(0, 3)
                .join("; ")}
              {places.length > 3 && "; ..."}
            </div>
          )}
          <Field
            label="What did you change? (optional)"
            value={note}
            onText={setNote}
            max={NOTE_LIMIT}
          />
          <div className="actions">
            <button type="submit" className="primary" disabled={save.isPending || outrun}>
              {save.isPending ? "Saving..." : `Save as version ${newest + 1}`}
            </button>
            <button type="button" disabled={save.isPending} onClick={() => setDropping(true)}>
              Drop changes
            </button>
          </div>
        </div>
      )}
      {dropping && (
        <Confirm
          title="Drop your changes?"
          confirm="Drop them"
          cancel="Keep editing"
          onCancel={() => setDropping(false)}
          onConfirm={drop}
        >
          The text goes back to version {newest}.
        </Confirm>
      )}
    </form>
  );
}
