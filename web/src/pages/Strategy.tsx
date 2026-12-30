import { Link } from "react-router";
import type { Campaign } from "../api/client";
import { type Strategy, useStrategy } from "../api/strategy";
import { Findings } from "../components/Findings";
import { Reading } from "../components/Reading";
import { RunLink } from "../components/RunLink";
import { Loading, Notice, Problem, Tag } from "../components/ui";
import { useMay } from "../lib/may";
import { count, list, older, settingNames } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./Strategy.css";

/** What the last run found out about audience, market and positioning, and the plan. */
export function StrategyPage() {
  const campaign = useCurrentCampaign();
  const query = useStrategy(campaign);
  const strategy = query.data;
  if (!strategy) {
    if (query.isPending) return <Loading what="the strategy" />;
    return (
      <Problem
        title="The strategy could not be loaded"
        error={query.error}
        retry={() => void query.refetch()}
      />
    );
  }
  const { parts, plan } = strategy;
  const common = commonMaker(strategy);
  if (parts.length === 0 && !plan) return <Nothing campaign={campaign} strategy={strategy} />;
  const sections = [
    ...parts.map((part) => ({ id: `found-${part.step_id}`, title: part.title })),
    ...(plan ? [{ id: "marketing-plan", title: "Marketing plan" }] : []),
  ];
  return (
    <>
      <Origin campaign={campaign} strategy={strategy} />
      {sections.length > 1 && (
        <nav className="contents" aria-label="On this page">
          {sections.map(({ id, title }) => (
            <a key={id} href={`#${id}`}>
              {title}
            </a>
          ))}
        </nav>
      )}
      {parts.map((part) => (
        <section key={part.step_id} className="finding panel" aria-labelledby={`found-${part.step_id}`}>
          <h2 id={`found-${part.step_id}`} tabIndex={-1}>
            {part.title} {part.edited && <Tag>Edited</Tag>}
          </h2>
          {part.taken_over && !common && (
            <p className="sub">
              Found out in the <RunLink run={part.made_by} /> and taken over from there.
            </p>
          )}
          <Reading html={part.html} />
          <Findings claims={part.claims} sources={part.sources} />
        </section>
      ))}
      {plan && (
        <section className="finding panel" aria-labelledby="marketing-plan">
          <div className="heading">
            <h2 id="marketing-plan" tabIndex={-1}>
              Marketing plan {plan.outdated && <Tag kind="warning">Older {list(plan.outdated_by)}</Tag>}
            </h2>
            <Link to={`/campaigns/${campaign.id}/content/${plan.id}`}>
              Version {plan.version} of this text
            </Link>
          </div>
          <Reading html={plan.html} />
        </section>
      )}
    </>
  );
}

/** The one earlier run that all findings were taken over from, if there is one. */
function commonMaker({ parts }: Strategy) {
  const [first, ...others] = parts.map((part) => (part.taken_over ? part.made_by : null));
  return first && others.every((maker) => maker?.id === first.id) ? first : null;
}

/** Which run the findings are from, and whether they still fit. */
function Origin({ campaign, strategy }: { campaign: Campaign; strategy: Strategy }) {
  const { run, lost, has_run } = strategy;
  const common = commonMaker(strategy);
  const again = useMay("edit") && (
    <Link to={`/campaigns/${campaign.id}/plan`}>Plan a new run</Link>
  );
  if (!run) {
    return (
      has_run && (
        <Notice kind={lost > 0 ? "warning" : "info"} actions={again}>
          {noResearch(lost)}
        </Notice>
      )
    );
  }
  return (
    <>
      <p className="sub">
        {common ? (
          <>
            Found out in the <RunLink run={common} />. The <RunLink run={run} /> took it over.
          </>
        ) : (
          <>
            From the <RunLink run={run} />
          </>
        )}{" "}
        {run.simulated && <Tag>Simulated</Tag>}
      </p>
      {run.outdated && (
        <Notice
          kind="warning"
          title={`These findings answer ${older(run.outdated_by)}`}
          actions={again}
        >
          {settingNames(run.outdated_by)} changed after this run, in a point that they depend on.
        </Notice>
      )}
      {lost > 0 && (
        <Notice kind="warning">
          The {lost === 1 ? "record of a later run" : `records of ${lost} later runs`} cannot be read
          or {lost === 1 ? "was" : "were"} deleted, so this is what an earlier run found out.
        </Notice>
      )}
      {!run.newest && lost === 0 && (
        <Notice>
          {campaign.run?.running
            ? "A new run is going on. Its findings replace these as soon as it has them."
            : "The last run has no findings of its own, so these are from an earlier one."}
        </Notice>
      )}
    </>
  );
}

function noResearch(lost: number): string {
  return lost > 0
    ? `Research is kept in the record of its run only, and ${count(lost, "record")} of this campaign cannot be read or ${lost === 1 ? "was" : "were"} deleted. A new run does the research again.`
    : "The runs of this campaign did no research about audience, market or positioning.";
}

function Nothing({ campaign, strategy }: { campaign: Campaign; strategy: Strategy }) {
  if (campaign.run?.running) {
    return (
      <div className="empty">
        <h2>Nothing found out yet</h2>
        <p role="status">The run is going on. Its findings appear here as soon as it has them.</p>
      </div>
    );
  }
  return (
    <div className="empty">
      <h2>{strategy.has_run ? "No findings" : "No strategy yet"}</h2>
      <p>
        {strategy.has_run
          ? noResearch(strategy.lost)
          : "A run finds out about the audience, the market and the positioning first. You then read here what it found, and on what basis."}
      </p>
      <Link className="button primary" to={`/campaigns/${campaign.id}/plan`}>
        Open the plan
      </Link>
    </div>
  );
}
