import type { UseQueryResult } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { useMay } from "../../lib/may";
import { capital, count } from "../../lib/text";
import { Loading, PageTitle, Problem, When } from "../ui";
import "./profiles.css";

/** The page with every brand, or with every audience. */
export function ProfileList<Saved extends { id: string; campaigns: number; updated_at: string }>({
  word,
  path,
  query,
  line,
  empty,
}: {
  /** "brand" or "audience". */
  word: string;
  path: string;
  query: UseQueryResult<Saved[]>;
  line: (saved: Saved) => { name: string; about: string };
  /** What one is for. */
  empty: ReactNode;
}) {
  const words = `${word}s`;
  const saved = query.data ?? [];
  const mayEdit = useMay("edit");
  const create = mayEdit && (
    <Link className="button primary" to={`${path}/new`}>
      <Plus />
      New {word}
    </Link>
  );
  return (
    <>
      <div className="heading">
        <PageTitle>{capital(words)}</PageTitle>
        {saved.length > 0 && create}
      </div>
      {query.isPending && <Loading what={words} />}
      {query.error && (
        <Problem
          title={`The ${words} could not be loaded`}
          error={query.error}
          retry={() => void query.refetch()}
        />
      )}
      {query.data?.length === 0 && (
        <div className="empty">
          <h2>No {words} yet</h2>
          <p>{empty}</p>
          {!mayEdit && <p>An editor can make the first one.</p>}
          {create}
        </div>
      )}
      {saved.length > 0 && (
        <table className="profiles">
          <caption className="hidden">Your {words}</caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Used by</th>
              <th scope="col">Last change</th>
            </tr>
          </thead>
          <tbody>
            {saved.map((one) => {
              const { name, about } = line(one);
              return (
                <tr key={one.id}>
                  <td>
                    <Link className="open" to={`${path}/${one.id}`}>
                      {name}
                    </Link>
                    <span className="sub">{about}</span>
                  </td>
                  <td>{one.campaigns > 0 ? count(one.campaigns, "campaign") : "No campaign"}</td>
                  <td>
                    <When at={one.updated_at} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </>
  );
}
