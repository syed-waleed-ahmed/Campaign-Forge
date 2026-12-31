import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Campaign, CampaignSummary } from "../api/client";
import { SORTS, type Sort, type TableQuery, manageApi, merge, useTable } from "../api/manage";
import { keys, useCampaignTypes, useStoreCampaign } from "../api/queries";
import { STATUSES } from "../components/CampaignStatus";
import { NeedsYou } from "../components/campaigns/Attention";
import { Filters } from "../components/campaigns/Filters";
import { type Action, RowMenu } from "../components/campaigns/RowMenu";
import { Delete, Duplicate } from "../components/campaigns/questions";
import { Loading, Notice, PageTitle, Problem, State, When } from "../components/ui";
import { useMay } from "../lib/may";
import { count, runLabel, runMark } from "../lib/text";
import "../components/campaigns/campaigns.css";

export function Campaigns() {
  const [query, change] = useTableQuery();
  const table = useTable(query);
  const types = useCampaignTypes();
  const rows = merge(table.data?.pages ?? []);
  const filtered = query.search !== "" || query.status !== "" || query.type !== "";
  // Without a filter and without a row there is nothing to search in.
  const empty = table.data && !table.isPlaceholderData && rows.length === 0 && !filtered;
  const typeName = (id: string) => types.data?.find((type) => type.id === id)?.name ?? id;
  const { message, asked, choose, close, open, deleted } = useActions();
  const mayEdit = useMay("edit");
  const create = mayEdit && (
    <Link className="button primary" to="/campaigns/new/brief">
      <Plus />
      New campaign
    </Link>
  );

  return (
    <>
      <div className="heading">
        <PageTitle>Campaigns</PageTitle>
        {table.data && !empty && create}
      </div>
      {message}
      <NeedsYou />
      {!empty && <Filters query={query} types={types.data ?? []} onChange={change} />}
      {table.isPending && <Loading what="campaigns" />}
      {table.error && (
        <Problem
          title="The campaigns could not be loaded"
          error={table.error}
          retry={() => void table.refetch()}
        />
      )}
      {empty && (
        <div className="empty">
          <h2>No campaigns yet</h2>
          <p>
            A campaign starts with a brief: the product, who it is for and what you want to reach.
            You then see the plan and approve it before anything is generated.
          </p>
          {!mayEdit && <p>An editor has to start the first one.</p>}
          {create}
          <Link to="/?status=archived">See archived campaigns</Link>
        </div>
      )}
      {table.data && !empty && (
        <p className="hidden" role="status">
          {count(rows.length, "campaign")} {table.hasNextPage ? "so far" : "found"}
        </p>
      )}
      {table.data && rows.length === 0 && filtered && (
        <div className="empty">
          <p>
            {query.status === "archived" && !query.search && !query.type
              ? "No campaign is archived."
              : "No campaign matches."}
          </p>
          <button type="button" onClick={() => change({ search: "", status: "", type: "" })}>
            Show all campaigns
          </button>
        </div>
      )}
      {rows.length > 0 && (
        <table className="campaigns" aria-busy={table.isPlaceholderData}>
          <caption className="hidden">
            Your {query.status === "archived" ? "archived " : ""}campaigns, sorted by{" "}
            {SORTS[query.sort].toLowerCase()}
          </caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Status</th>
              <th scope="col">Texts</th>
              <th scope="col" className="when">
                Started
              </th>
              <th scope="col" className="when">
                Last change
              </th>
              <th scope="col">
                <span className="hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((campaign) => (
              <Row
                key={campaign.id}
                campaign={campaign}
                type={typeName(campaign.workflow)}
                onChoose={(action) => choose(action, campaign)}
              />
            ))}
          </tbody>
        </table>
      )}
      {table.hasNextPage && (
        <button
          type="button"
          onClick={() => void table.fetchNextPage()}
          disabled={table.isFetchingNextPage}
        >
          {table.isFetchingNextPage ? "Loading..." : "Show more"}
        </button>
      )}
      {asked?.action === "duplicate" && (
        <Duplicate campaign={asked.campaign} onDone={open} onClose={close} />
      )}
      {asked?.action === "delete" && (
        <Delete campaign={asked.campaign} onDone={() => deleted(asked.campaign)} onClose={close} />
      )}
    </>
  );
}

function Row({
  campaign,
  type,
  onChoose,
}: {
  campaign: CampaignSummary;
  type: string;
  onChoose: (action: Action) => void;
}) {
  const { product, status } = campaign;
  const run = runToShow(campaign);
  // A campaign without content is still at its brief.
  const page = campaign.items === 0 && campaign.run_status === null ? "brief" : "content";
  return (
    <tr>
      <td>
        <Link className="open" to={`/campaigns/${campaign.id}/${page}`}>
          {campaign.name}
        </Link>
        <span className="sub">
          {type}
          {product && product !== campaign.name && ` for ${product}`}
        </span>
      </td>
      <td>
        <State mark={STATUSES[status].mark}>{STATUSES[status].name}</State>
        {run && (
          <span className="sub">
            <State mark={runMark(run)}>
              {run === "failed" || run === "cancelled"
                ? `Run ${runLabel(run).toLowerCase()}`
                : runLabel(run)}
            </State>
          </span>
        )}
      </td>
      <td>
        {campaign.items || "None"}
        {campaign.outdated > 0 && (
          <span className="sub caution">
            {campaign.outdated} written for an older brief, brand or source
          </span>
        )}
      </td>
      <td className="when">
        <When at={campaign.created_at} />
      </td>
      <td className="when">
        <When at={campaign.updated_at} />
      </td>
      <td className="actions-cell">
        <RowMenu
          name={campaign.name}
          archived={campaign.archived_at !== null}
          onChoose={onChoose}
        />
      </td>
    </tr>
  );
}

/** The state of the last run, if it says more than the status of the campaign. */
function runToShow({ status, run_status: run }: CampaignSummary): CampaignSummary["run_status"] {
  if (run === "completed") return null;
  // Whoever took the campaign live has decided about a run that is over.
  const live = status === "active" || status === "completed";
  return live && (run === "failed" || run === "cancelled") ? null : run;
}

/** What the table shows, as the address says it. */
function useTableQuery(): [TableQuery, (part: Partial<TableQuery>, typing?: boolean) => void] {
  const [params, setParams] = useSearchParams();
  const sort = params.get("sort") ?? "";
  const query: TableQuery = {
    search: params.get("search") ?? "",
    status: (params.get("status") ?? "") as TableQuery["status"],
    type: params.get("type") ?? "",
    sort: sort in SORTS ? (sort as Sort) : "updated",
  };
  const change = (part: Partial<TableQuery>, typing = false) => {
    const { sort: order, ...filters } = { ...query, ...part };
    const wanted = Object.entries({ ...filters, sort: order === "updated" ? "" : order });
    setParams(new URLSearchParams(wanted.filter(([, value]) => value !== "")), {
      replace: typing,
    });
  };
  return [query, change];
}

/** What a row can do, the question it asks first, and what it says afterwards. */
function useActions() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const store = useStoreCampaign();
  const [question, setQuestion] = useState<{ action: Action; campaign: CampaignSummary } | null>(
    null,
  );
  const [gone, setGone] = useState<CampaignSummary | null>(null);
  const archive = useMutation({
    mutationFn: ({ campaign, action }: { campaign: CampaignSummary; action: Action }) =>
      action === "archive" ? manageApi.archive(campaign.id) : manageApi.unarchive(campaign.id),
    onSuccess: store,
  });
  const close = () => setQuestion(null);

  let message: ReactNode = null;
  if (archive.error) {
    message = <Problem title="The campaign was not moved" error={archive.error} />;
  } else if (archive.data) {
    const archived = archive.data.archived_at !== null;
    const { campaign } = archive.variables;
    message = (
      <Done
        key={`${campaign.id}-${archive.submittedAt}`}
        action={
          <button
            type="button"
            onClick={() =>
              archive.mutate({ campaign, action: archived ? "unarchive" : "archive" })
            }
          >
            Undo
          </button>
        }
      >
        {`"${campaign.name}" is ${archived ? "in the archive" : "back in the table"}.`}
      </Done>
    );
  } else if (gone) {
    message = <Done key={gone.id}>{`"${gone.name}" was deleted.`}</Done>;
  }
  return {
    message,
    asked: question,
    choose: (action: Action, campaign: CampaignSummary) => {
      archive.reset();
      setGone(null);
      if (action === "duplicate" || action === "delete") setQuestion({ action, campaign });
      else archive.mutate({ campaign, action });
    },
    close,
    open: (copy: Campaign) => {
      store(copy);
      void navigate(`/campaigns/${copy.id}/brief`);
    },
    deleted: (campaign: CampaignSummary) => {
      close();
      setGone(campaign);
      client.removeQueries({ queryKey: keys.campaign(campaign.id) });
      void client.invalidateQueries({ queryKey: keys.campaigns });
    },
  };
}

/** What just happened. It takes the focus, because the row that had it is gone. */
function Done({ children, action }: { children: string; action?: ReactNode }) {
  const line = useRef<HTMLDivElement>(null);
  useEffect(() => line.current?.focus(), []);
  return (
    <div ref={line} tabIndex={-1} className="done">
      <Notice actions={action}>{children}</Notice>
    </div>
  );
}
