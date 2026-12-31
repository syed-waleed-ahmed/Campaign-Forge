import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router";
import { type Campaign, type Content, type ContentSummary, type Note, api } from "../api/client";
import { keys, useComparison, useContent, useVersions } from "../api/queries";
import { ComparePicker, CompareView } from "../components/CompareView";
import { type Draft, Editor } from "../components/editor/Editor";
import { focusOn } from "../components/editor/form";
import { LeaveGuard } from "../components/LeaveGuard";
import { Notes } from "../components/Notes";
import { Refine } from "../components/refine/Refine";
import { Sending, SendingState } from "../components/sending/Sending";
import { SendToWebhook } from "../components/SendToWebhook";
import { TextCheck } from "../components/TextCheck";
import { TextReview } from "../components/TextReview";
import { Back, Loading, Notice, Problem, Tag, When } from "../components/ui";
import { Versions } from "../components/Versions";
import { useCheck } from "../lib/check";
import { FORMS, placeLabel } from "../lib/forms";
import { useMay } from "../lib/may";
import { useNews } from "../lib/news";
import { list, originLabel } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";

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
  /** Beside the title, for the button of a part further down. */
  const [tools, setTools] = useState<HTMLElement | null>(null);
  const restore = useMutation({
    mutationFn: (number: number) => api.restore(campaign.id, item.id, number, newest),
    onSuccess: (restored, number) => {
      store(restored);
      setSearch({});
      tell(`Version ${number} is restored as version ${restored.version.number}.`);
    },
  });

  // The newest version is for editing. While a draft of an older one is open, it is for reading.
  // A draft stays in its form, also if the person gets a role that only reads.
  const mayEdit = useMay("edit");
  const older = version !== null && (version !== newest || outrun);
  const reading = older || (!mayEdit && draft === null);
  const form = reading ? undefined : FORMS[item.kind];
  const label = (place: string) => placeLabel(item.kind, place);
  const [heard, hear] = useState("");
  const check = useCheck(
    campaign.id,
    form && content.data,
    form && draft ? draft.data : null,
    (notes: Note[]) =>
      hear(`To check: ${notes.map((note) => `${label(note.path)}: ${note.quote}`).join("; ")}`),
  );
  useNamedField(form !== undefined && content.data !== undefined);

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
    text = form ? (
      <Editor
        campaign={campaign}
        item={item}
        parts={form}
        saved={content.data}
        draft={draft}
        setDraft={setDraft}
        check={check}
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
                {mayEdit && (
                  <button
                    type="button"
                    disabled={restore.isPending || draft !== null}
                    onClick={() => restore.mutate(version)}
                  >
                    Restore this version
                  </button>
                )}
                <Link to="?">Back to the newest</Link>
              </>
            }
          >
            {!mayEdit
              ? null
              : draft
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
          className="reading panel"
          lang={content.data.language ?? undefined}
          aria-busy={content.isPlaceholderData}
          dangerouslySetInnerHTML={{ __html: content.data.html }}
        />
      </>
    );
  }

  return (
    // Only the version that is on the page can be sent from it, and not with changes in it.
    <Sending campaign={campaign} text={draft === null && !reading ? item : null}>
      <div className="heading">
        <div className="titleline">
          <Back to={`/campaigns/${campaign.id}/content`}>All texts</Back>
          <h2 ref={heading} tabIndex={-1}>
            {item.title}{" "}
            {item.outdated && <Tag kind="warning">Older {list(item.outdated_by)}</Tag>}{" "}
            {item.simulated && <Tag>Simulated</Tag>}
          </h2>
          {(form || !mayEdit) && compared === null && content.data && (
            <p className="sub">
              Version {content.data.version.number}. {originLabel(content.data.version)},{" "}
              <When at={content.data.version.created_at} />.
            </p>
          )}
        </div>
        <div className="actions tools" ref={setTools} />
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
              tools={tools}
              data={content.data.data}
              blocked={draft !== null}
              store={store}
              tell={tell}
              label={label}
              lang={content.data.language ?? undefined}
            />
          )}
          {compared === null ? (
            text
          ) : (
            <Compare
              campaign={campaign.id}
              item={item}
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
          {compared === null && content.data && (
            <TextReview campaign={campaign.id} content={content.data} unsaved={draft !== null} />
          )}
          {compared === null && content.data && (
            <TextCheck rules={content.data.word_rules} messages={check.messages} label={label} />
          )}
          {compared === null &&
            content.data &&
            (form ? (
              <>
                <p className="hidden" role="status">
                  {heard}
                </p>
                <Notes notes={check.notes} label={label} open={focusOn} />
                {check.failed && (
                  <p role="status">What to check is not up to date. {check.failed}</p>
                )}
              </>
            ) : (
              <Notes notes={content.data.notes} label={label} />
            ))}
          {compared === null && !older && <SendingState item={item} />}
          {compared === null && content.data && content.data.review !== null && (
            <SendToWebhook
              campaign={campaign.id}
              item={item.id}
              version={content.data.version.number}
              approved={content.data.review === "approved"}
              outdated_by={content.data.outdated_by}
              newest={content.data.version.number === newest}
            />
          )}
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
    </Sending>
  );
}

/**
 * Opens the text at the field that the address names, such as `#emails.1.body`: where the launch
 * check or the fact sheet has found something. Once, and not again after a save.
 */
function useNamedField(ready: boolean) {
  const { hash, key } = useLocation();
  const opened = useRef("");
  useEffect(() => {
    if (!ready || !hash || opened.current === key) return;
    opened.current = key;
    focusOn(hash.slice(1));
  }, [ready, hash, key]);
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
                  outdated_by: content.outdated_by,
                  review: content.review,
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
  item: ContentSummary;
  old: number;
  newer: number;
  versions: Content["version"][];
  onChange: (old: number, newer: number) => void;
}) {
  const comparison = useComparison(campaign, item.id, old, newer);
  return (
    <section className="comparison" aria-labelledby="compare">
      <div className="heading">
        <h3 id="compare">Compare versions</h3>
        <Link className="button quiet" to="?">
          <X />
          Close
        </Link>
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
      {comparison.data && <CompareView kind={item.kind} comparison={comparison.data} />}
    </section>
  );
}
