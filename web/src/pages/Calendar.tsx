import { CalendarDays, Download, List, Mail, Megaphone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { Campaign } from "../api/client";
import { type CalendarEntry, resultsApi, useCalendar } from "../api/results";
import { Wide } from "../components/MetricsTable";
import { NotReady, SendPart, Sending } from "../components/sending/Sending";
import { Loading, Problem } from "../components/ui";
import { weeksOf } from "../lib/calendar";
import { useMay } from "../lib/may";
import { shortDay, weekdayText } from "../lib/metrics";
import { capital } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./Calendar.css";

/** The posts and emails by day: in weeks, or as a list. */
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
  return (
    <Sending campaign={campaign}>
      <Plan campaign={campaign} start={start} entries={entries} />
    </Sending>
  );
}

interface Shown {
  campaign: Campaign;
  start: string | null;
  entries: CalendarEntry[];
}

const VIEWS = [
  { name: "Weeks", icon: CalendarDays },
  { name: "List", icon: List },
] as const;

function Plan({ campaign, start, entries }: Shown) {
  const mayEdit = useMay("edit");
  // Seven columns do not fit on a phone.
  const [view, setView] = useState<(typeof VIEWS)[number]["name"]>(() =>
    window.innerWidth < 768 ? "List" : "Weeks",
  );
  return (
    <>
      <div className="heading">
        <p className="lead">
          {start === null
            ? "Day 1 is the first day of the campaign."
            : `The campaign starts on ${weekdayText(start)}.`}
          {entries.some((entry) => entry.kind === "email") &&
            " An email sent on day 0 of its sequence goes out on day 1."}{" "}
          {mayEdit && (
            <Link to={`/campaigns/${campaign.id}/launch`}>
              {start === null ? "Enter the dates" : "Change the dates"}
            </Link>
          )}
        </p>
        <div className="actions">
          <div className="views" role="group" aria-label="View">
            {VIEWS.map(({ name, icon: Icon }) => (
              <button
                key={name}
                type="button"
                className="quiet"
                aria-pressed={view === name}
                onClick={() => setView(name)}
              >
                <Icon />
                {name}
              </button>
            ))}
          </div>
          {start !== null && (
            <a
              className="button"
              href={resultsApi.exportUrl(campaign.id, "calendar.ics")}
              title="For your calendar program"
              download
            >
              <Download />
              iCalendar
            </a>
          )}
        </div>
      </div>
      <NotReady campaign={campaign} />
      {view === "Weeks" ? (
        <Weeks campaign={campaign} start={start} entries={entries} />
      ) : (
        <Agenda campaign={campaign} start={start} entries={entries} />
      )}
    </>
  );
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Weeks({ campaign, start, entries }: Shown) {
  return (
    <Wide label="Posts and emails by week">
      <table className="weeks">
        <thead>
          <tr>
            <th scope="col">Week</th>
            {WEEKDAYS.map((name, index) => (
              <th key={name} scope="col">
                {start === null ? <span className="hidden">{`Day ${index + 1} of it`}</span> : name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeksOf(start, entries).map((week, index) => (
            <tr key={index}>
              <th scope="row">{index + 1}</th>
              {week.map(({ day, date, entries }) => (
                <td key={day} className={day < 1 ? "outside" : undefined}>
                  <p className="date">
                    {date === null ? (
                      `Day ${day}`
                    ) : (
                      <time dateTime={date} title={`Day ${day}`}>
                        {shortDay(date)}
                      </time>
                    )}
                  </p>
                  {entries.length > 0 && (
                    <ul>
                      {entries.map((entry) => (
                        <li key={entry.tag}>
                          <Entry campaign={campaign} entry={entry} />
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Wide>
  );
}

function Agenda({ campaign, entries }: Shown) {
  const days = new Map<number, CalendarEntry[]>();
  for (const entry of entries) days.set(entry.day, [...(days.get(entry.day) ?? []), entry]);
  return (
    <ol className="agenda panel">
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
                <Entry campaign={campaign} entry={entry} />
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

function Entry({ campaign, entry }: { campaign: Campaign; entry: CalendarEntry }) {
  const email = entry.kind === "email";
  const Icon = email ? Mail : Megaphone;
  const item = campaign.content.find((candidate) => candidate.id === entry.content_id);
  return (
    <div className="planned">
      <Link to={`/campaigns/${campaign.id}/content/${entry.content_id}`}>
        <span className="sub">
          <Icon />
          {email ? `Email ${entry.number}` : `${capital(entry.channel)}, ${entry.format}`}
        </span>
        <span className="what">{entry.label}</span>
      </Link>
      {item && <SendPart campaign={campaign.id} item={item} part={entry.number} />}
    </div>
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
