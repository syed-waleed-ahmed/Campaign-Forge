import { Link } from "react-router";
import type { CampaignSummary } from "../api/client";
import { useCampaignTypes, useCampaigns } from "../api/queries";
import { Loading, PageTitle, Problem, State } from "../components/ui";
import { campaignState, count, moment } from "../lib/text";

export function Campaigns() {
  const campaigns = useCampaigns();
  const types = useCampaignTypes();
  const rows = campaigns.data?.pages.flatMap((page) => page.campaigns) ?? [];
  const typeName = (id: string) => types.data?.find((type) => type.id === id)?.name ?? id;

  return (
    <>
      <div className="heading">
        <PageTitle>Campaigns</PageTitle>
        {rows.length > 0 && (
          <Link className="button primary" to="/campaigns/new/brief">
            New campaign
          </Link>
        )}
      </div>
      {campaigns.isPending && <Loading what="campaigns" />}
      {campaigns.error && (
        <Problem
          title="The campaigns could not be loaded"
          error={campaigns.error}
          retry={() => void campaigns.refetch()}
        />
      )}
      {campaigns.data && rows.length === 0 && (
        <div className="empty">
          <h2>No campaigns yet</h2>
          <p>
            A campaign starts with a brief: the product, who it is for and what you want to reach.
            You then see the plan and approve it before anything is generated.
          </p>
          <Link className="button primary" to="/campaigns/new/brief">
            New campaign
          </Link>
        </div>
      )}
      {rows.length > 0 && (
        <table className="campaigns">
          <caption className="hidden">Your campaigns, last changed first</caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Status</th>
              <th scope="col">Texts</th>
              <th scope="col">Last change</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((campaign) => (
              <Row key={campaign.id} campaign={campaign} type={typeName(campaign.workflow)} />
            ))}
          </tbody>
        </table>
      )}
      {campaigns.hasNextPage && (
        <button
          type="button"
          onClick={() => void campaigns.fetchNextPage()}
          disabled={campaigns.isFetchingNextPage}
        >
          {campaigns.isFetchingNextPage ? "Loading..." : "Show more"}
        </button>
      )}
    </>
  );
}

function Row({ campaign, type }: { campaign: CampaignSummary; type: string }) {
  const state = campaignState(campaign);
  // A campaign without content is still at its brief.
  const page = campaign.items === 0 && campaign.run_status === null ? "brief" : "content";
  return (
    <tr>
      <td>
        <Link to={`/campaigns/${campaign.id}/${page}`}>{campaign.name}</Link>
        <span className="sub">{type}</span>
      </td>
      <td>
        <State mark={state.mark}>{state.label}</State>
      </td>
      <td>
        {campaign.items || "None"}
        {campaign.outdated > 0 && (
          <span className="sub caution">
            {count(campaign.outdated, "answers", "answer")} an older brief
          </span>
        )}
      </td>
      <td>{moment(campaign.updated_at)}</td>
    </tr>
  );
}
