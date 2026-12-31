import { Link } from "react-router";
import { type BrandCheck, useBrandCheck, useStartBrandCheck } from "../api/brands";
import type { Campaign } from "../api/client";
import { Back, Loading, Notice, Problem, State, Tag } from "../components/ui";
import { placesByText } from "../lib/brand";
import { useMay } from "../lib/may";
import { type Mark, capital, count, list, moment } from "../lib/text";
import "../components/brands/brands.css";
import { useCurrentCampaign } from "./Campaign";

type Rule = BrandCheck["rules"][number];
type Verdict = NonNullable<BrandCheck["verdict"]>;

const KINDS: Record<Rule["kind"], string> = {
  disclaimer: "Required",
  banned_term: "Banned",
  preferred_term: "To use",
};
const RESULTS: Record<Rule["kind"], Record<Rule["status"], [label: string, mark: Mark]>> = {
  disclaimer: {
    kept: ["In every text that needs it", "done"],
    broken: ["Missing", "failed"],
    unused: ["Missing", "failed"],
    not_checked: ["No text needs it yet", "open"],
  },
  banned_term: {
    kept: ["In no text", "done"],
    broken: ["Found", "failed"],
    unused: ["In no text", "done"],
    not_checked: ["No text yet", "open"],
  },
  preferred_term: {
    kept: ["Used", "done"],
    broken: ["Not used", "skipped"],
    unused: ["Not used", "skipped"],
    not_checked: ["No text yet", "open"],
  },
};

/** The result of the brand check, rule by rule, with the reason. */
export function BrandCheckPage() {
  const campaign = useCurrentCampaign();
  const check = useBrandCheck(campaign);
  const mayEdit = useMay("edit");
  if (check.error) {
    return (
      <Problem
        title="The brand check could not be loaded"
        error={check.error}
        retry={() => void check.refetch()}
      />
    );
  }
  if (!check.data) return <Loading what="the brand check" />;
  const { brand, rules } = check.data;
  if (!brand?.name) {
    return (
      <div className="empty">
        <h2>{brand ? "The brand of this campaign was deleted" : "This campaign has no brand"}</h2>
        <p>With a brand, this page shows which of its rules the texts keep.</p>
        {mayEdit ? (
          <Link className="button primary" to={`/campaigns/${campaign.id}/brief`}>
            Choose a brand in the brief
          </Link>
        ) : (
          <p>An editor can choose one in the brief.</p>
        )}
      </div>
    );
  }
  return (
    <>
      <div className="heading">
        <div className="titleline">
          <Back to={`/campaigns/${campaign.id}/content`}>All texts</Back>
          <h2>
            Brand check: <Link to={`/brands/${brand.id}`}>{brand.name}</Link>
          </h2>
        </div>
      </div>
      <section className="brand-check" aria-labelledby="words">
        <h3 id="words">Words and sentences</h3>
        <p className="hint">
          Checked by code for the newest texts whenever this page opens. No model call.
        </p>
        {rules.length > 0 ? (
          <CodeRules campaign={campaign.id} rules={rules} />
        ) : (
          <p>The brand has no words and no required sentences.</p>
        )}
      </section>
      <Judged campaign={campaign} check={check.data} />
    </>
  );
}

function CodeRules({ campaign, rules }: { campaign: string; rules: Rule[] }) {
  return (
    <table className="brand-rules">
      <caption className="hidden">Words and sentences of the brand</caption>
      <thead>
        <tr>
          <th scope="col">Rule</th>
          <th scope="col">Result</th>
          <th scope="col">Where</th>
        </tr>
      </thead>
      <tbody>
        {rules.map((rule) => {
          const [label, mark] = RESULTS[rule.kind][rule.status];
          return (
            <tr key={`${rule.kind} ${rule.rule}`}>
              <th scope="row">
                <span className="sub">
                  {KINDS[rule.kind]}
                  {rule.where && ` in ${rule.where}`}
                </span>
                {rule.rule}
              </th>
              <td>
                <State mark={mark}>{label}</State>
              </td>
              <td>
                {placesByText(rule.places).map(({ id, title, fields }) => (
                  <span className="place" key={id}>
                    <Link to={`/campaigns/${campaign}/content/${id}`}>{title}</Link>
                    {fields && `, ${fields}`}
                  </span>
                ))}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Judged({ campaign, check }: { campaign: Campaign; check: BrandCheck }) {
  const start = useStartBrandCheck(campaign);
  const mayEdit = useMay("edit");
  const { verdict, running, problem, can_check, expected_calls } = check;
  return (
    <section className="brand-check" aria-labelledby="judged">
      <h3 id="judged">Voice and guidelines {verdict?.simulated && <Tag>Simulated</Tag>}</h3>
      <p className="hint">
        {!verdict
          ? "A model judges them. That has not been done for this campaign."
          : verdict.simulated
            ? "A model judges them. The offline demo does not."
            : `Judged by a model, ${moment(verdict.checked_at)}: ${list(verdict.texts.map((title) => title.toLowerCase()))}.`}
      </p>
      {verdict && !verdict.simulated && <Stale verdict={verdict} />}
      {verdict && <Verdicts verdict={verdict} />}
      {problem && !running && (
        <Notice kind="error" title="The last check has no result">
          {problem}
        </Notice>
      )}
      {start.error && <Problem title="The check did not start" error={start.error} />}
      <div className="actions">
        {mayEdit ? (
          <button
            type="button"
            disabled={!can_check || running || start.isPending}
            onClick={() => start.mutate()}
          >
            {running || start.isPending
              ? "Checking..."
              : `${verdict ? "Check again" : "Check now"} (${count(expected_calls, "model call")})`}
          </button>
        ) : (
          <span className="hint">An editor can start this check.</span>
        )}
        {!can_check && <span className="hint">There is no text to check yet.</span>}
        <span className="hidden" role="status">
          {running && "The check is running."}
        </span>
      </div>
    </section>
  );
}

/** What the verdict does not know. */
function Stale({ verdict }: { verdict: Verdict }) {
  const changed = [
    ...verdict.changed.map((title) => `the ${title.toLowerCase()}`),
    ...(verdict.brand_changed ? ["the brand"] : []),
  ];
  if (changed.length === 0) return null;
  return (
    <Notice kind="warning">
      {capital(list(changed))} {changed.length > 1 ? "have" : "has"} changed since. This is what the
      model said before.
    </Notice>
  );
}

function Verdicts({ verdict }: { verdict: Verdict }) {
  return (
    <>
      {verdict.voice !== null && (
        <p>
          <strong>Voice: {verdict.voice} of 5.</strong> {verdict.notes.join(" ")}
        </p>
      )}
      {verdict.rules.length > 0 && (
        <table className="brand-rules">
          <caption className="hidden">Guidelines of the brand</caption>
          <thead>
            <tr>
              <th scope="col">Rule</th>
              <th scope="col">Result</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {verdict.rules.map((rule) => (
              <tr key={`${rule.kind} ${rule.rule}`}>
                <th scope="row">
                  <span className="sub">{capital(rule.kind)}</span>
                  {rule.rule}
                </th>
                <td>
                  {rule.kept === null ? (
                    <State mark="open">Not judged</State>
                  ) : rule.kept ? (
                    <State mark="done">Kept</State>
                  ) : (
                    <State mark="failed">Not kept</State>
                  )}
                </td>
                <td>{rule.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
