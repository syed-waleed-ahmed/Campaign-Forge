import { Link } from "react-router";
import type { Campaign } from "../api/client";
import { type CalendarEntry, resultsApi, useCalendar } from "../api/results";
import { Loading, Problem } from "../components/ui";
import { weekdayText } from "../lib/metrics";
import { useCurrentCampaign } from "./Campaign";
import "./Calendar.css";

/** The posts and emails by day, as a list: it reads the same on a phone and with a keyboard. */
export function Calendar() {
  const campaign = useCurrentCampaign();
  const calendar = useCalendar(campaign.id);
  if (calendar.isPending) return <Loading what="the calendar" />;
  if (!calendar.data) {
    return (
      <Problem
        title="The calendar could not be loaded"
        error={calendar.error}
        retry={() => void calendar.refetch()}
      />
    );
  }
  const { start, entries } = calendar.data;
  if (entries.length === 0) return <Nothing campaign={campaign} />;
  const days = new Map<number, CalendarEntry[]>();
  for (const entry of entries) days.set(entry.day, [...(days.get(entry.day) ?? []), entry]);
  return (
    <>
      <p className="lead">
        {start === null
          ? "Day 1 is the first day of the campaign."
          : `The campaign starts on ${weekdayText(start)}.`}
        {entries.some((entry) => entry.kind === "email") &&
          " An email sent on day 0 of its sequence goes out on day 1."}{" "}
        <Link to={`/campaigns/${campaign.id}/launch`}>
          {start === null ? "Enter the dates" : "Change the dates"}
        </Link>
      </p>
      {start !== null && (
        <p>
          <a href={resultsApi.exportUrl(campaign.id, "calendar.ics")} download>
            Download for your calendar program (iCalendar)
          </a>
        </p>
      )}
      <ol className="agenda">
        {[...days].map(([day, listed]) => (
          <li key={day}>
            <h2>
              {listed[0]?.date ? (
                <>
                  {weekdayText(listed[0].date)} <span className="sub">Day {day}</span>
                </>
              ) : (
                `Day ${day}`
              )}
            </h2>
            <ul>
              {listed.map((entry) => (
                <li key={entry.tag}>
                  <span className="sub">
                    {entry.kind === "email" ? `Email ${entry.number}` : `${entry.channel}, ${entry.format}`}
                  </span>
                  <Link to={`/campaigns/${campaign.id}/content/${entry.content_id}`}>
                    {entry.label}
                  </Link>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </>
  );
}

function Nothing({ campaign }: { campaign: Campaign }) {
  const written = campaign.content.length > 0;
  return (
    <div className="empty">
      <h2>{written ? "No posts and no emails" : "Nothing has been generated yet"}</h2>
      <p>
        {written
          ? "The calendar shows social posts and emails. This campaign has other texts only."
          : "The posts and emails appear here on their days as soon as they are written."}
      </p>
      <Link className="button" to={`/campaigns/${campaign.id}/${written ? "content" : "plan"}`}>
        {written ? "See the texts" : "Open the plan"}
      </Link>
    </div>
  );
}
