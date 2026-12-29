import { useState } from "react";
import { Link } from "react-router";
import { type Audience, type AudienceUse, useAudiences } from "../../api/audiences";
import { audienceState } from "../../lib/audience";
import { Confirm } from "../ui";
import "../profiles/profiles.css";

/**
 * Fills the audience of a brief from a saved one. The brief keeps a copy: a later change of the
 * saved audience is shown here, and taken over only by a click.
 */
export function AudienceChoice({
  campaign,
  use,
  text,
  onChange,
}: {
  /** The campaign, if it is saved already. */
  campaign: string | null;
  use: AudienceUse | null;
  /** The audience in the brief. */
  text: string;
  onChange: (use: AudienceUse | null, text: string) => void;
}) {
  const audiences = useAudiences();
  const [asking, setAsking] = useState<Audience | null>(null);
  const saved = audiences.data;
  if (!saved) return null; // the text above can be written without them
  const chosen = saved.find((one) => one.id === use?.id);
  const state = audienceState(use, text, saved);
  const take = (audience: Audience) => {
    setAsking(null);
    onChange({ id: audience.id, revision: audience.revision }, audience.brief_text);
  };
  const choose = (id: string) => {
    const next = saved.find((one) => one.id === id);
    if (!next) onChange(null, text);
    // Only words of your own can be lost: the text of a saved audience is still there.
    else if (!text.trim() || state === "same") take(next);
    else setAsking(next);
  };
  const keep = campaign && text.trim() && (state === "own" || state === "gone") && (
    <Link to={`/audiences/new?from=${campaign}`}>Save this audience for other campaigns</Link>
  );
  if (saved.length === 0 && !use) return keep ? <p className="hint">{keep}</p> : null;
  return (
    <div className="field">
      <label htmlFor="audience-choice">Or use a saved one</label>
      <select
        id="audience-choice"
        value={use?.id ?? ""}
        aria-describedby="audience-choice-hint"
        onChange={(event) => choose(event.target.value)}
      >
        <option value="">None</option>
        {use && !chosen && <option value={use.id}>Deleted</option>}
        {saved.map((audience) => (
          <option key={audience.id} value={audience.id}>
            {audience.profile.name}
          </option>
        ))}
      </select>
      <p className="hint" id="audience-choice-hint">
        {state === "own" && "It fills the text above."}
        {state === "gone" && "It was deleted. The text above stays."}
        {state === "same" && "The text above is a copy. You can change it for this campaign."}
        {state === "edited" && "You changed the text above. The saved one stays as it is."}
        {state === "older" && "It has changed since. This campaign keeps the text above."}{" "}
        {keep || <Link to="/audiences">Your audiences</Link>}
      </p>
      {chosen && (state === "edited" || state === "older") && (
        <button type="button" onClick={() => setAsking(chosen)}>
          {state === "older" ? "Use the new text" : "Use the saved text again"}
        </button>
      )}
      {asking && (
        <Confirm
          title="Replace the audience in this brief?"
          confirm={`Use "${asking.profile.name}"`}
          cancel="Keep the text"
          onCancel={() => setAsking(null)}
          onConfirm={() => take(asking)}
        >
          The text of "{asking.profile.name}" takes the place of the one in the brief.
        </Confirm>
      )}
    </div>
  );
}
