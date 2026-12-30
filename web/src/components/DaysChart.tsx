import { useId, useState } from "react";
import type { Day } from "../api/results";
import { MEASURES, METRICS, dayText, daysBetween, isOfSite, metricText } from "../lib/metrics";
import { count } from "../lib/text";
import { MetricsTable } from "./MetricsTable";
import "./DaysChart.css";

/** What can be drawn. The visits are a line of their own, beside no other. */
const DRAWN = [...MEASURES, "visits", "key_events"] as const;
type Measure = (typeof DRAWN)[number];

/** How one number went from day to day. A day that no file has leaves a gap in the line. */
export function DaysChart({ days }: { days: Day[] }) {
  const id = useId();
  const measured = DRAWN.filter((name) => days.some((day) => day[name] !== null));
  const [wanted, setWanted] = useState<Measure>("clicks");
  const [pointed, setPointed] = useState<number | null>(null);
  const measure = measured.includes(wanted) ? wanted : (measured[0] ?? "clicks");

  const first = days[0]?.name ?? "";
  const last = days[days.length - 1]?.name ?? "";
  const span = Math.max(daysBetween(first, last), 1);
  const points = days.flatMap((day) => {
    const value = day[measure];
    return value === null ? [] : [{ day: day.name, at: daysBetween(first, day.name), value }];
  });
  const top = ceiling(Math.max(...points.map((point) => point.value), 0));
  const x = (at: number) => (at / span) * 1000;
  const y = (value: number) => 100 - (value / top) * 100;

  let line = "";
  // A day on its own is no line, but a dot: the round ends of a line to itself.
  let alone = "";
  points.forEach((point, index) => {
    const follows = points[index - 1]?.at === point.at - 1;
    const next = points[index + 1]?.at === point.at + 1;
    const place = `${x(point.at)} ${y(point.value)}`;
    if (follows || next) line += `${follows ? "L" : "M"}${place}`;
    else alone += `M${place}h0`;
  });

  // A day that has only visits says nothing about the channels.
  const reported = days.filter((day) => day.channels > 0);
  const all = Math.max(...reported.map((day) => day.channels), 0);
  const fewer = isOfSite(measure) ? null : daysWithFewer(reported, all);

  const reach = points.map((point) => point.value);
  const label = METRICS[measure].label;
  const said = `${label} from ${dayText(first)} to ${dayText(last)}: between ${metricText(measure, Math.min(...reach))} and ${metricText(measure, Math.max(...reach))} on a day.`;
  const at = pointed === null ? undefined : points[pointed];

  return (
    <figure className="days">
      <figcaption>
        <label htmlFor={id}>Day by day:</label>{" "}
        <select id={id} value={measure} onChange={(event) => setWanted(event.target.value as Measure)}>
          {measured.map((name) => (
            <option key={name} value={name}>
              {METRICS[name].label}
            </option>
          ))}
        </select>
      </figcaption>
      <div className="plot">
        <div className="scale" aria-hidden="true">
          <span>{metricText(measure, top)}</span>
          <span>0</span>
        </div>
        <div
          className="area"
          onPointerMove={(event) => {
            const frame = event.currentTarget.getBoundingClientRect();
            setPointed(nearest(points, ((event.clientX - frame.left) / frame.width) * span));
          }}
          onPointerLeave={() => setPointed(null)}
        >
          <svg
            role="img"
            aria-label={`${said} Every day is in the table below.`}
            viewBox="0 0 1000 100"
            preserveAspectRatio="none"
          >
            <path className="grid" d="M0 0H1000M0 50H1000M0 100H1000" />
            <path className="line" d={line} />
            <path className="alone" d={alone} />
            {at && <path className="dot" d={`M${x(at.at)} ${y(at.value)}h0`} />}
          </svg>
          {at && (
            <>
              <span className="cross" style={{ insetInlineStart: `${x(at.at) / 10}%` }} />
              <span
                className={at.at > span / 2 ? "tip tip-before" : "tip"}
                style={{ insetInlineStart: `${x(at.at) / 10}%` }}
              >
                {dayText(at.day)}: <strong>{metricText(measure, at.value)}</strong>
              </span>
            </>
          )}
        </div>
        <div className="ends" aria-hidden="true">
          <span>{dayText(first)}</span>
          <span>{dayText(last)}</span>
        </div>
      </div>
      {fewer && (
        <p className="hint">
          {fewer} rows from fewer channels than the other days. The line can be lower there for that
          reason alone. The table shows where.
        </p>
      )}
      <details>
        <summary>Every day as a table</summary>
        <MetricsTable
          label="Results by day"
          first="Day"
          rows={days.map((day) => ({
            key: day.name,
            name: (
              <>
                {dayText(day.name)}
                {day.channels > 0 && day.channels < all && (
                  <span className="sub">
                    {day.channels} of {all} channels
                  </span>
                )}
              </>
            ),
            metrics: day,
          }))}
        />
      </details>
    </figure>
  );
}

/** "1 of 7 days, the last one, has": a channel without a row makes a day look like a bad one. */
function daysWithFewer(days: Day[], all: number): string | null {
  const fewer = days.filter((day) => day.channels < all).length;
  if (fewer === 0) return null;
  const last = (days[days.length - 1]?.channels ?? all) < all;
  const which = !last ? "" : fewer === 1 ? ", the last one," : ", also the last one,";
  return `${fewer} of ${count(days.length, "day")}${which} ${fewer === 1 ? "has" : "have"}`;
}

/** The next round number: 1, 2 or 5 with zeros. */
function ceiling(value: number): number {
  if (value <= 0) return 1;
  const size = 10 ** Math.floor(Math.log10(value));
  return ([1, 2, 5].find((step) => step * size >= value) ?? 10) * size;
}

function nearest(points: { at: number }[], at: number): number | null {
  let best: number | null = null;
  points.forEach((point, index) => {
    const known = best === null ? undefined : points[best];
    if (!known || Math.abs(point.at - at) < Math.abs(known.at - at)) best = index;
  });
  return best;
}
