import { type ReactNode, useId, useState } from "react";
import { Link } from "react-router";
import type { Campaign } from "../api/client";
import {
  type Rate,
  type TestPlan,
  type TextComparison,
  type TextResult,
  useTextComparison,
} from "../api/results";
import { CHANNEL_METRICS, SITE_METRICS, hasSome, metricText, share } from "../lib/metrics";
import { count } from "../lib/text";
import { MetricsTable, Value, Wide } from "./MetricsTable";
import { Loading, Notice, Problem } from "./ui";

/** Differences to choose from, relative to the measured rate. */
const LIFTS = [0.1, 0.2, 0.3, 0.5];
const RATES: Record<Rate, { label: string; hits: string; base: string; ahead: string }> = {
  click: {
    label: "Click rate",
    hits: "clicks",
    base: "impressions",
    ahead: "has the higher click rate",
  },
  conversion: {
    label: "Conversion rate",
    hits: "conversions",
    base: "clicks",
    ahead: "has the higher conversion rate",
  },
  key_event: {
    label: "Key events per visit",
    hits: "key events",
    base: "visits",
    ahead: "has more key events per visit",
  },
};

/** The key events of a visit are no share of it: there can be several. */
const rateText = (rate: Rate, value: number) =>
  rate === "key_event" ? metricText("key_events_per_visit", value) : share(value);

/** The rates that the numbers of the texts can have. */
function ratesOf(texts: TextResult[]): Rate[] {
  const numbers = texts.map((text) => text.metrics);
  const reported: Rate[] = hasSome(numbers, CHANNEL_METRICS) ? ["click", "conversion"] : [];
  return hasSome(numbers, SITE_METRICS) ? [...reported, "key_event"] : reported;
}

const nameOf = (text: TextResult) =>
  `${text.channel} ${text.kind === "email" ? text.number : `${text.kind} ${text.number}`}, version ${text.version}`;

/** The page of a text, in the version that was published. */
export function TextLink({
  campaign,
  text,
  children,
}: {
  campaign: Campaign;
  text: { content_id: string; version: number };
  children: ReactNode;
}) {
  return (
    <Link to={`/campaigns/${campaign.id}/content/${text.content_id}?version=${text.version}`}>
      {children}
    </Link>
  );
}

/** Texts as rows of a table, each with a link to it. */
export function textRows(campaign: Campaign, texts: TextResult[]) {
  return texts.map((text) => ({
    key: text.tag,
    name: (
      <>
        <TextLink campaign={campaign} text={text}>
          {nameOf(text)}
        </TextLink>
        <span className="sub">{text.label}</span>
      </>
    ),
    metrics: text.metrics,
  }));
}

export function TextResults({ campaign, texts }: { campaign: Campaign; texts: TextResult[] }) {
  return (
    <>
      <MetricsTable label="Results by text" first="Text" rows={textRows(campaign, texts)} />
      {texts.length > 1 && <CompareTexts campaign={campaign} texts={texts} />}
    </>
  );
}

/** Two texts of one channel if there are such: only then is the text what differs. */
function firstPair(texts: TextResult[]): [string, string] {
  for (const text of texts) {
    const other = texts.find(({ tag, channel }) => tag !== text.tag && channel === text.channel);
    if (other) return [text.tag, other.tag];
  }
  return [texts[0]?.tag ?? "", texts[1]?.tag ?? ""];
}

function CompareTexts({ campaign, texts }: { campaign: Campaign; texts: TextResult[] }) {
  const id = useId();
  const tags = texts.map((text) => text.tag);
  const [chosen, setChosen] = useState<[string, string]>(["", ""]);
  const [wanted, setRate] = useState<Rate>("click");
  const rates = ratesOf(texts);
  const rate = rates.includes(wanted) ? wanted : (rates[0] ?? "click");
  const [lift, setLift] = useState(0.2);
  // An import can be deleted, and a text with it.
  const [start, next] = firstPair(texts);
  const first = tags.includes(chosen[0]) ? chosen[0] : start;
  const second = tags.includes(chosen[1]) ? chosen[1] : next;
  const same = first === second;
  const comparison = useTextComparison(campaign.id, { first, second, rate, lift }, !same);

  const choice = (label: string, value: string, change: (value: string) => void) => (
    <label>
      {label}{" "}
      <select value={value} onChange={(event) => change(event.target.value)}>
        {texts.map((text) => (
          <option key={text.tag} value={text.tag}>
            {nameOf(text)}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <section className="compare-texts" aria-labelledby={id}>
      <h3 id={id}>Compare two texts</h3>
      <div className="picker">
        {choice("First", first, (value) => setChosen([value, second]))}
        {choice("Second", second, (value) => setChosen([first, value]))}
        <label>
          By{" "}
          <select value={rate} onChange={(event) => setRate(event.target.value as Rate)}>
            {rates.map((name) => (
              <option key={name} value={name}>
                {RATES[name].label.toLowerCase()}
              </option>
            ))}
          </select>
        </label>
        <label>
          Smallest difference that matters{" "}
          <select value={lift} onChange={(event) => setLift(Number(event.target.value))}>
            {LIFTS.map((value) => (
              <option key={value} value={value}>
                {share(value)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {same && <p>Choose two different texts.</p>}
      {!same && comparison.isPending && <Loading what="the comparison" />}
      {!same && comparison.error && (
        <Problem title="They could not be compared" error={comparison.error} />
      )}
      {!same && comparison.data && <Verdict comparison={comparison.data} />}
    </section>
  );
}

function Verdict({ comparison }: { comparison: TextComparison }) {
  const { first, second, needed, state } = comparison;
  const names = RATES[comparison.rate];
  const sides = [first, second].map((side) => (
    <li key={side.text.tag}>
      {nameOf(side.text)}:{" "}
      {side.hits === null || side.base === null
        ? `no number of ${side.hits === null ? names.hits : names.base}`
        : `${metricText("conversions", side.hits)} ${names.hits} of ${count(side.base, names.base, names.base)}`}
      {side.share !== null && side.share <= 1 && (
        <>
          , <strong>{rateText(comparison.rate, side.share)}</strong>
        </>
      )}
    </li>
  ));
  return (
    <Notice title={TITLES[state](comparison)}>
      <ul>{sides}</ul>
      {state === "no_data" && (
        <p>
          A share needs both numbers, and not more {names.hits} than {names.base}.
        </p>
      )}
      {state === "not_enough" && (
        <p>
          {needed === null
            ? `No test can be planned from this rate of the first text with a difference of ${share(comparison.lift)}.`
            : `To see a difference of ${share(comparison.lift)}, each text needs ${count(needed, names.base, names.base)}. Until then the one that is ahead may only be lucky.`}
        </p>
      )}
      {comparison.p_value !== null && (
        <p>
          {comparison.p_value < 0.001
            ? "Chance alone gives such a difference in less than 0.1% of cases."
            : `Chance alone gives such a difference in ${share(Number(comparison.p_value.toFixed(3)))} of cases.`}{" "}
          {comparison.rate === "key_event" &&
            "That holds if hardly any visit has more than one key event. "}
          {first.text.channel === second.text.channel &&
            "The channel decides who sees which text, so other reasons are possible too."}
        </p>
      )}
      {first.text.channel !== second.text.channel && (
        <p>They ran in different channels. That alone can make the difference.</p>
      )}
    </Notice>
  );
}

const TITLES: Record<TextComparison["state"], (comparison: TextComparison) => string> = {
  no_data: () => "These numbers cannot be compared",
  not_enough: () => "Not enough data yet",
  no_difference: () => "No clear difference",
  first: ({ first, rate }) => `${nameOf(first.text)} ${RATES[rate].ahead}`,
  second: ({ second, rate }) => `${nameOf(second.text)} ${RATES[rate].ahead}`,
};

export function TestSizes({ tests }: { tests: TestPlan[] }) {
  return (
    <details>
      <summary>What each variant needs, for {count(tests.length, "measured rate")}</summary>
      <p className="lead">
        Before a difference can be told from chance, each of two variants needs so many impressions
        for a click rate{tests.some(({ rate }) => rate === "key_event") && ", visits for key events"}{" "}
        or clicks for a conversion rate. It starts from the rates you measured, with 5% false alarms,
        and finds 80% of real differences.
      </p>
      <Wide label="Size for each variant">
        <table className="metrics">
          <thead>
            <tr>
              <th scope="col">Measured</th>
              {LIFTS.map((lift) => (
                <th key={lift} scope="col">
                  {share(lift)} better
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {tests.map((test) => (
              <tr key={`${test.name} ${test.rate}`}>
                <th scope="row">
                  {test.name}{" "}
                  <span className="sub">
                    {RATES[test.rate].label} {rateText(test.rate, test.hits / test.base)}:{" "}
                    {metricText("conversions", test.hits)} {RATES[test.rate].hits} of{" "}
                    {count(test.base, RATES[test.rate].base, RATES[test.rate].base)}
                  </span>
                </th>
                {test.sizes.map((size) => (
                  <td key={size.lift}>
                    <Value>
                      {size.per_variant === null ? null : metricText("clicks", size.per_variant)}
                    </Value>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Wide>
    </details>
  );
}
