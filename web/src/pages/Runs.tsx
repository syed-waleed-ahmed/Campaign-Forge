import { Link, useSearchParams } from "react-router";
import type { RunStatus } from "../api/client";
import { type RunListItem, useRuns } from "../api/runs";
import { EditReport } from "../components/learning/EditReport";
import { Loading, Notice, PageTitle, Problem, State, When } from "../components/ui";
import { FILTERS, rest, runName, runState } from "../lib/runs";
import { count, runMark } from "../lib/text";
import "./Runs.css";

const NUMBER = new Intl.NumberFormat("en");

/** Every run of the user, whatever program started it. */
export function Runs() {
  const [search, setSearch] = useSearchParams();
  const status = FILTERS.find((name) => name === search.get("status")) ?? null;
  const runs = useRuns(status);
  const pages = runs.data?.pages ?? [];
  const rows = pages.flatMap((page) => page.runs);
  const newest = pages[0];
  const unreadable = newest?.unreadable ?? [];
  const filter = (value: string) => setSearch(value ? { status: value } : {}, { replace: true });

  return (
    <>
      <div className="heading">
        <PageTitle>Runs</PageTitle>
        {(rows.length > 0 || status) && (
          <div className="filter">
            {newest && <span role="status">{count(newest.total, "run")}</span>}
            <label>
              Status{" "}
              <select value={status ?? ""} onChange={(event) => filter(event.target.value)}>
                <option value="">All</option>
                {FILTERS.map((name) => (
                  <option key={name} value={name}>
                    {runName(name)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
      </div>
      {runs.isPending && <Loading what="runs" />}
      {runs.error && (
        <Problem
          title="The runs could not be loaded"
          error={runs.error}
          retry={() => void runs.refetch()}
        />
      )}
      {unreadable.length > 0 && (
        <Notice
          kind="warning"
          title={`${count(unreadable.length, "stored run")} cannot be read`}
        >
          The record is damaged, or a newer version wrote it: {unreadable.join(", ")}
        </Notice>
      )}
      {newest && rows.length === 0 && <NoRuns status={status} />}
      {rows.length > 0 && (
        <table className="runs">
          <caption className="hidden">Your runs, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Run</th>
              <th scope="col">Status</th>
              <th scope="col">Steps</th>
              <th scope="col" className="number wide">
                Calls
              </th>
              <th scope="col" className="number wide">
                Tokens
              </th>
              <th scope="col" className="wide">
                Started
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((run) => (
              <Row key={run.id} run={run} />
            ))}
          </tbody>
        </table>
      )}
      {runs.hasNextPage && (
        <button
          type="button"
          onClick={() => void runs.fetchNextPage()}
          disabled={runs.isFetchingNextPage}
        >
          {runs.isFetchingNextPage ? "Loading..." : "Show more"}
        </button>
      )}
      {rows.length > 0 && <EditReport />}
    </>
  );
}

function NoRuns({ status }: { status: RunStatus | null }) {
  if (status) {
    return (
      <p>
        No run has this status. <Link to="/runs">Show all runs</Link>
      </p>
    );
  }
  return (
    <div className="empty">
      <h2>No runs yet</h2>
      <p>
        A run is one execution of a workflow: the steps, the model calls and the results. The runs
        of your campaigns appear here, and those that you start in another way.
      </p>
      <Link className="button primary" to="/">
        See your campaigns
      </Link>
    </div>
  );
}

function Row({ run }: { run: RunListItem }) {
  const others = rest(run.steps_failed, run.steps_skipped);
  return (
    <tr>
      <td>
        <Link className="open" to={`/runs/${run.id}`}>
          {run.workflow}
        </Link>
        <span className="sub">
          {run.campaign ? (
            <>
              Campaign <Link to={`/campaigns/${run.campaign.id}/content`}>{run.campaign.name}</Link>
            </>
          ) : (
            run.id
          )}
        </span>
        <span className="sub narrow">{run.created_at && <When at={run.created_at} />}</span>
      </td>
      <td>
        <State mark={runMark(run.status)}>{runState(run)}</State>
      </td>
      <td>
        {run.steps_done} of {run.steps_total}
        {others.length > 0 && (
          <span className={run.steps_failed > 0 ? "sub caution" : "sub"}>{others.join(", ")}</span>
        )}
      </td>
      <td className="number wide">{NUMBER.format(run.llm_calls)}</td>
      <td className="number wide">
        {NUMBER.format(run.total_tokens)}
        {!run.usage_complete && <span className="sub">or more</span>}
      </td>
      <td className="wide">{run.created_at && <When at={run.created_at} />}</td>
    </tr>
  );
}
