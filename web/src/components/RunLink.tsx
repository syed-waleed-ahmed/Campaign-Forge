import { Link } from "react-router";
import { moment } from "../lib/text";

/** An earlier run by the time it started. Nobody knows that after `memory forget`. */
export function RunLink({ run }: { run: { id: string; started_at: string | null } }) {
  return (
    <Link to={`/runs/${run.id}`}>
      {run.started_at ? `run of ${moment(run.started_at)}` : `run ${run.id}`}
    </Link>
  );
}
