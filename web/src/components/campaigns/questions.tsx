import { useMutation, useQuery } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";
import type { Campaign, CampaignSummary } from "../../api/client";
import { NAME_LIMIT } from "../../api/limits";
import { type Extent, manageApi } from "../../api/manage";
import { keys } from "../../api/queries";
import { count, list } from "../../lib/text";
import { Dialog } from "../Dialog";
import { Field, Problem } from "../ui";

/** Asks for the name of the copy, and whether the texts come along. */
export function Duplicate({
  campaign,
  onDone,
  onClose,
}: {
  campaign: CampaignSummary;
  onDone: (copy: Campaign) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(`${campaign.name} (copy)`.slice(0, NAME_LIMIT));
  const [texts, setTexts] = useState(false);
  const copy = useMutation({
    mutationFn: () => manageApi.duplicate(campaign.id, { name: name.trim(), texts }),
    onSuccess: onDone,
  });
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (name.trim() && name.length <= NAME_LIMIT) copy.mutate();
  };
  return (
    <Dialog title={`Duplicate "${campaign.name}"`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <Field
          label="Name of the copy"
          value={name}
          onText={setName}
          max={NAME_LIMIT}
          error={name.trim() ? undefined : "The copy needs a name"}
        />
        <p>
          The copy is a new draft with the same brief, sources, settings and facts. It has no
          dates, no approvals, no targets and no results.
        </p>
        {campaign.items > 0 && (
          <label className="choice">
            <input
              type="checkbox"
              checked={texts}
              onChange={(event) => setTexts(event.target.checked)}
            />
            Take the newest {count(campaign.items, "text", "texts")} along
          </label>
        )}
        {copy.error && <Problem title="The campaign was not duplicated" error={copy.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={copy.isPending}>
            Duplicate
          </button>
          <button type="button" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** Says what will be gone before it deletes. */
export function Delete({
  campaign,
  onDone,
  onClose,
}: {
  campaign: CampaignSummary;
  onDone: () => void;
  onClose: () => void;
}) {
  const extent = useQuery({
    queryKey: [...keys.campaign(campaign.id), "extent"],
    queryFn: () => manageApi.extent(campaign.id),
    staleTime: 0,
  });
  const remove = useMutation({
    mutationFn: () => manageApi.remove(campaign.id),
    onSuccess: onDone,
  });
  return (
    <Dialog title={`Delete "${campaign.name}"?`} onClose={onClose}>
      {extent.data && (
        <p>
          This deletes {list(parts(extent.data))}. It cannot be undone.
          {campaign.archived_at === null && " To only hide the campaign, archive it."}
        </p>
      )}
      {extent.isPending && <p role="status">Looking at what belongs to it...</p>}
      {extent.error && <Problem title="The campaign could not be read" error={extent.error} />}
      {remove.error && <Problem title="The campaign was not deleted" error={remove.error} />}
      <div className="actions">
        <button type="button" className="primary" onClick={onClose}>
          Keep it
        </button>
        <button
          type="button"
          disabled={!extent.data || remove.isPending}
          onClick={() => remove.mutate()}
        >
          Delete for good
        </button>
      </div>
    </Dialog>
  );
}

function parts({ texts, versions, runs, imports, messages }: Extent) {
  return [
    "the brief",
    ...(texts > 0
      ? [`${count(texts, "text")} with ${count(versions, "version")}`]
      : []),
    ...(runs > 0 ? [`the ${runs === 1 ? "record of its run" : `records of ${runs} runs`}`] : []),
    ...(imports > 0 ? [`${count(imports, "import")} of results`] : []),
    ...(messages > 0 ? [`${count(messages, "message")} to the assistant`] : []),
  ];
}
