import { useState } from "react";
import { Link } from "react-router";
import { type Attention, useAttention } from "../../api/manage";
import { useMay } from "../../lib/may";
import { type Mark, count } from "../../lib/text";
import { State } from "../ui";

const SHOWN = 5;
const MARKS: Record<Attention["reason"], Mark> = {
  approval: "waiting",
  paused: "waiting",
  interrupted: "waiting",
  failed: "failed",
  outdated: "warning",
};

/** The campaigns that wait for the person, one line each. Nothing at all if none does. */
export function NeedsYou() {
  const attention = useAttention();
  const mayEdit = useMay("edit");
  const mayApprove = useMay("approve");
  const data = (attention.data ?? []).filter(({ reason }) =>
    reason === "approval" ? mayApprove : mayEdit,
  );
  const [all, setAll] = useState(false);
  if (data.length === 0) return null;
  return (
    <section className="needs-you" aria-labelledby="needs-you">
      <h2 id="needs-you">Needs you now</h2>
      <ul>
        {(all ? data : data.slice(0, SHOWN)).map((entry) => (
          <li key={entry.campaign_id}>
            <State mark={MARKS[entry.reason]}>
              <span>
                <Link className="open" to={`/campaigns/${entry.campaign_id}/content`}>
                  {entry.name}
                </Link>{" "}
                {reason(entry)}
              </span>
            </State>
          </li>
        ))}
      </ul>
      {!all && data.length > SHOWN && (
        <button type="button" onClick={() => setAll(true)}>
          Show all {data.length}
        </button>
      )}
    </section>
  );
}

function reason({ reason, detail, outdated }: Attention): string {
  switch (reason) {
    case "approval":
      return "The run waits for your approval.";
    case "paused":
      return `The run is paused${detail ? `: ${detail}` : ""}.`;
    case "failed":
      return "The run failed.";
    case "interrupted":
      return "The server stopped during the run.";
    case "outdated":
      return `${count(outdated, "text was", "texts were")} written for an older brief, brand or source.`;
  }
}
