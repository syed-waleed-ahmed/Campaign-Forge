import { useParams, useSearchParams } from "react-router";
import {
  AUDIENCES,
  type Audience,
  type AudienceProfile,
  audiencesApi,
  useAudience,
  useAudienceDraft,
} from "../api/audiences";
import { AudienceFields } from "../components/audiences/AudienceFields";
import { AudienceDetails, OnlyEditors } from "../components/members/Details";
import { ProfileEditor, ProfilePage, type ProfileType } from "../components/profiles/ProfileEditor";
import { Loading, Notice, PageTitle, Problem } from "../components/ui";
import { type AudienceForm, audienceForm, audienceText, fitsAudience } from "../lib/audience";
import { useMayWrite } from "../lib/may";
import { count } from "../lib/text";
import "../components/profiles/profiles.css";

const uses = (campaigns: number) => count(campaigns, "campaign uses", "campaigns use");
const TYPE: ProfileType<Audience, AudienceForm> = {
  word: "audience",
  path: "/audiences",
  key: AUDIENCES,
  shownIn: [],
  name: (audience) => audience.profile.name,
  version: (audience) => audience.revision,
  form: (audience) => audienceForm(audience.profile),
  fits: fitsAudience,
  one: audiencesApi.one,
  change: (audience, form) =>
    audiencesApi.change(audience.id, audience.revision, audienceText(form)),
  remove: audiencesApi.remove,
  onChange: (campaigns) =>
    `${uses(campaigns)} it and ${campaigns === 1 ? "keeps the text it" : "keep the text they"} ` +
    "took over. After a change, the brief offers the new text.",
  onDelete: (campaigns) =>
    `${uses(campaigns)} it and ${campaigns === 1 ? "keeps its" : "keep their"} text.`,
};

export function NewAudience() {
  const campaign = useSearchParams()[0].get("from");
  const draft = useAudienceDraft(campaign);
  return (
    <>
      <PageTitle>New audience</PageTitle>
      {draft.isLoading ? (
        <Loading what="the audience of the campaign" />
      ) : (
        <>
          {draft.error && (
            <Problem
              title="The audience of the campaign could not be loaded"
              error={draft.error}
              retry={() => void draft.refetch()}
            />
          )}
          {draft.data && <FromCampaign draft={draft.data} />}
          <AudienceEditor
            key={draft.data ? "draft" : "empty"}
            saved={null}
            draft={draft.data}
            campaign={draft.data ? campaign : null}
          />
        </>
      )}
    </>
  );
}

function FromCampaign({ draft }: { draft: AudienceProfile }) {
  return (
    <Notice title="Taken from the campaign. Nothing is saved yet.">
      {draft.personas.length > 0
        ? "The description is from its brief, the personas are from its last run."
        : "The description is from its brief."}
    </Notice>
  );
}

export function AudiencePage() {
  const { audienceId = "" } = useParams();
  return (
    <ProfilePage type={TYPE} profile={useAudience(audienceId)}>
      {(audience) => <AudienceEditor key={audienceId} saved={audience} campaign={null} />}
    </ProfilePage>
  );
}

function AudienceEditor({
  saved,
  draft,
  campaign,
}: {
  saved: Audience | null;
  draft?: AudienceProfile | undefined;
  /** Where the draft is from. */
  campaign: string | null;
}) {
  if (!useMayWrite()) {
    return saved ? (
      <AudienceDetails audience={saved.profile} />
    ) : (
      <OnlyEditors what="an audience" />
    );
  }
  return (
    <ProfileEditor
      type={TYPE}
      saved={saved}
      start={audienceForm(saved?.profile ?? draft ?? {})}
      create={(form) => audiencesApi.create(audienceText(form), campaign)}
    >
      {(fields) => <AudienceFields {...fields} />}
    </ProfileEditor>
  );
}
