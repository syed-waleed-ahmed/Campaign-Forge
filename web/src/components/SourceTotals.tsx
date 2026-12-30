import { Fragment } from "react";
import type { Campaign } from "../api/client";
import type { Overlap } from "../api/results";
import type { NotCounted, Source, TotalsPreview } from "../api/resultSources";
import { useMay } from "../lib/may";
import { METRICS, dayText, metricText } from "../lib/metrics";
import { partOf, whyText } from "../lib/sources";
import { capital, count, list } from "../lib/text";
import { Value, Wide } from "./MetricsTable";
import { TextLink } from "./TextResults";
import { Notice } from "./ui";

/** What a service says about the posts or emails that a campaign sent there. */
export function Totals({
  campaign,
  source,
  preview,
}: {
  campaign: Campaign;
  source: Source;
  preview: TotalsPreview;
}) {
  const { name } = source;
  const one = partOf(source.id);
  const { counted, dropped, incomplete, left_out: leftOut, more } = preview;
  const asked = counted.length + leftOut.length;
  const named = preview.overlaps.map((overlap) => overlap.in_file);
  const others = preview.file_channels.filter((channel) => !named.includes(channel));
  return (
    <>
      <p>
        {asked === 0
          ? `This campaign has sent no ${one} to ${name} from here, so there is nothing to ask for.`
          : `${counted.length || "None"} of ${count(asked, one)} ${counted.length > 1 ? "have" : "has"} numbers.`}
        {counted.length > 0 &&
          ` They are totals since the ${one} went out, as ${name} has them now.`}
      </p>
      <Overlaps overlaps={preview.overlaps} />
      {counted.length > 0 && others.length > 0 && (
        <p className="hint">
          Your files have numbers for {list(others)} too. If that is another name for the same {one}s,
          they count twice.
        </p>
      )}
      {incomplete.length > 0 && (
        <Notice title="Some totals of the campaign will be empty">
          {capital(list(incomplete.map((metric) => METRICS[metric].label.toLowerCase())))}. {name} does
          not report every number, and a total needs it from every row.
        </Notice>
      )}
      {leftOut.length > 0 && (
        <Notice title={`${count(leftOut.length, `${one} is`, `${one}s are`)} left out`}>
          <ul>
            {groupsOf(leftOut).map((group, index) => (
              <li key={index}>
                <Reason campaign={campaign} name={name} group={group} />
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {more > 0 && (
        <p className="hint">
          {count(more, `older ${one} was`, `older ${one}s were`)} not asked about. One answer is about
          the newest {asked}.
        </p>
      )}
      {dropped.length > 0 && (
        <Notice
          kind="warning"
          title={count(dropped.length, "saved number goes", "saved numbers go")}
        >
          Another {one} of the same text in the same channel takes their place, and {name} says
          nothing newer about them.
          <ul>
            {dropped.map((part, index) => (
              <li key={index}>
                {part.label} ({part.channel}, {dayText(part.day)})
              </li>
            ))}
          </ul>
        </Notice>
      )}
      {preview.replaced > 0 && !preview.same_as && (
        <Notice title={`${count(preview.replaced, "earlier row is", "earlier rows are")} replaced`}>
          They are from an earlier answer of {name} about the same texts.
        </Notice>
      )}
      {counted.length > 0 && <Counted campaign={campaign} source={source} preview={preview} />}
    </>
  );
}

/** One row for each post or email. A number that nobody has of any of them gets no column. */
function Counted({
  campaign,
  source,
  preview: { counted },
}: {
  campaign: Campaign;
  source: Source;
  preview: TotalsPreview;
}) {
  const one = partOf(source.id);
  const shown = (["impressions", "clicks"] as const).filter((metric) =>
    counted.some((part) => part[metric] !== null),
  );
  const gap = counted.some((part) => shown.some((metric) => part[metric] === null));
  return (
    <>
      <Wide label={`${capital(one)}s in ${source.name}`}>
        <table className="metrics">
          <thead>
            <tr>
              <th scope="col">{capital(one)}</th>
              <th scope="col" className="words">
                Channel
              </th>
              <th scope="col">Day in UTC</th>
              {shown.map((metric) => (
                <th key={metric} scope="col">
                  {METRICS[metric].label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {counted.map((part, index) => (
              <tr key={index}>
                <th scope="row">
                  <TextLink campaign={campaign} text={part}>
                    {capital(part.kind)} {part.number}, version {part.version}
                  </TextLink>
                  <span className="sub">{part.label}</span>
                </th>
                <td className="words">
                  {part.channel}
                  <span className="sub">{part.account}</span>
                </td>
                <td>{dayText(part.day)}</td>
                {shown.map((metric) => (
                  <td key={metric}>
                    <Value>
                      {part[metric] === null ? null : metricText(metric, part[metric])}
                    </Value>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Wide>
      {gap && (
        <p className="hint">
          A dash: nobody knows this number. {source.name} says 0 also when a network reports nothing, so
          0 clicks count only if another {one} of the same account has some.
        </p>
      )}
    </>
  );
}

/** Those that are left out for the same reason are named together. */
function groupsOf(parts: NotCounted[]): NotCounted[][] {
  const groups = new Map<string, NotCounted[]>();
  for (const part of parts) {
    const reason = JSON.stringify([part.reason, part.state, part.stays]);
    groups.set(reason, [...(groups.get(reason) ?? []), part]);
  }
  return [...groups.values()];
}

function Reason({
  campaign,
  name,
  group,
}: {
  campaign: Campaign;
  name: string;
  group: NotCounted[];
}) {
  const [first] = group;
  if (!first) return null;
  return (
    <>
      {whyText(first, name)}:{" "}
      {group.map((part, index) => (
        <Fragment key={index}>
          {index > 0 && (index === group.length - 1 ? " and " : ", ")}
          <TextLink campaign={campaign} text={part}>
            {part.kind} {part.number} (version {part.version}
            {part.kind !== "email" && `, ${part.account}`})
          </TextLink>
        </Fragment>
      ))}
      .
      {first.stays &&
        (group.length === 1 ? " Its last saved number stays." : " Their last saved numbers stay.")}
    </>
  );
}

/** Where a file and a service have numbers that can be about the same posts. Only a person knows
 * if they are. */
export function Overlaps({ overlaps }: { overlaps: Overlap[] }) {
  const mayEdit = useMay("edit");
  if (overlaps.length === 0) return null;
  return (
    <Notice kind="warning" title="Some numbers may count twice">
      <ul>
        {overlaps.map((overlap) => (
          <li key={`${overlap.source} ${overlap.channel} ${overlap.in_file}`}>
            {overlapText(overlap)}
          </li>
        ))}
      </ul>
      All of them count. If they are about the same posts or emails,{" "}
      {mayEdit ? "keep only one of the two." : "an editor can delete one of the two."}
    </Notice>
  );
}

function overlapText({ service, channel, in_file: inFile, tags }: Overlap): string {
  const texts = tags.length > 0 ? list(tags) : "it";
  return channel.toLowerCase() === inFile.toLowerCase()
    ? `${channel}: a file and ${service} both have numbers for ${texts}.`
    : `${inFile} in a file and ${channel} in ${service}: both have numbers for ${texts}.`;
}
