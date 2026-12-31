import { useMutation } from "@tanstack/react-query";
import { ClipboardCheck, MessageSquare } from "lucide-react";
import { useRef, useState } from "react";
import { Link, NavLink, Outlet, useOutletContext, useParams } from "react-router";
import { ApiError, type Campaign } from "../api/client";
import { manageApi } from "../api/manage";
import { useRunProgress } from "../api/progress";
import { useCampaign, useStoreCampaign } from "../api/queries";
import { Assistant } from "../components/assistant/Assistant";
import { CampaignStatus } from "../components/CampaignStatus";
import { Loading, Notice, PageTitle, Problem } from "../components/ui";
import { useMay } from "../lib/may";

/** The id in the address of a campaign that is not saved yet. */
const NEW = "new";

/** The frame of a campaign's pages: its name and the way between brief, plan and content. */
export function CampaignFrame() {
  const { id = NEW } = useParams();
  const isNew = id === NEW;
  const query = useCampaign(id, !isNew);
  const campaign = query.data ?? null;
  const [asking, setAsking] = useState(false);
  const [question, setQuestion] = useState("");
  const opener = useRef<HTMLButtonElement>(null);
  const progress = useRunProgress(campaign);
  const outOfDate = query.error ?? (campaign?.run?.running ? progress.error : null);

  if (!isNew && !campaign) {
    if (query.isPending) return <Loading what="the campaign" />;
    if (query.error instanceof ApiError && query.error.status === 404) {
      return (
        <>
          <PageTitle>Campaign not found</PageTitle>
          <p>
            The address may be wrong, or the campaign belongs to another account.{" "}
            <Link to="/">See your campaigns</Link>
          </p>
        </>
      );
    }
    return (
      <Problem
        title="The campaign could not be loaded"
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }
  // One tree for a new and a saved campaign: the form must survive its first save.
  return (
    <>
      <div className="heading campaign-title">
        <div className="titleline">
          <PageTitle>{campaign?.name ?? "New campaign"}</PageTitle>
          {campaign && <CampaignStatus campaign={campaign} />}
        </div>
        {campaign && (
          <div className="actions">
            {campaign.content.length > 0 && (
              // It leads to the status, too: a campaign goes live after its check.
              <NavLink className="button" to={`/campaigns/${id}/launch`}>
                <ClipboardCheck />
                Launch check
              </NavLink>
            )}
            <button
              ref={opener}
              type="button"
              aria-expanded={asking}
              aria-controls={asking ? "assistant" : undefined}
              onClick={() => setAsking(!asking)}
            >
              <MessageSquare />
              Assistant
            </button>
          </div>
        )}
      </div>
      <nav className="tabs" aria-label="Campaign">
        <NavLink to={`/campaigns/${id}/brief`}>Brief</NavLink>
        {campaign && <NavLink to={`/campaigns/${id}/plan`}>Plan</NavLink>}
        {campaign && <NavLink to={`/campaigns/${id}/facts`}>Facts</NavLink>}
        {campaign && <NavLink to={`/campaigns/${id}/strategy`}>Strategy</NavLink>}
        {campaign && (
          <NavLink to={`/campaigns/${id}/content`}>Content</NavLink>
        )}
        {campaign && <NavLink to={`/campaigns/${id}/calendar`}>Calendar</NavLink>}
        {campaign && <NavLink to={`/campaigns/${id}/results`}>Results</NavLink>}
        {campaign && <NavLink to={`/campaigns/${id}/history`}>History</NavLink>}
      </nav>
      {outOfDate && campaign && (
        <Notice kind="warning" title="This page may be out of date">
          {outOfDate.message}
        </Notice>
      )}
      {campaign?.archived_at && <Archived campaign={campaign} />}
      <Outlet context={campaign} />
      {campaign && asking && (
        <Assistant
          campaign={campaign}
          question={question}
          onQuestion={setQuestion}
          onClose={() => {
            setAsking(false);
            opener.current?.focus();
          }}
        />
      )}
    </>
  );
}

function Archived({ campaign }: { campaign: Campaign }) {
  const store = useStoreCampaign();
  const mayEdit = useMay("edit");
  const back = useMutation({
    mutationFn: () => manageApi.unarchive(campaign.id),
    onSuccess: store,
  });
  return (
    <Notice
      actions={
        mayEdit && (
          <button type="button" disabled={back.isPending} onClick={() => back.mutate()}>
            Bring it back
          </button>
        )
      }
    >
      This campaign is in the archive, so the table of campaigns does not show it.{" "}
      {back.error?.message}
    </Notice>
  );
}

/** The campaign of the page. Only the brief can be open without one. */
export function useCurrentCampaign(): Campaign {
  const campaign = useOutletContext<Campaign | null>();
  if (!campaign) throw new Error("This page needs a saved campaign.");
  return campaign;
}
