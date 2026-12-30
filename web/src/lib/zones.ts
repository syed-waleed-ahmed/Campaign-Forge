/** Times on the clock of another place. The browser knows the rules of every time zone. */

/** What the clock says in a time zone: `2027-01-05` and `09:00`. */
export function clockIn(zone: string, at: Date): { date: string; time: string } {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at);
  const part = (name: string) => parts.find(({ type }) => type === name)?.value ?? "";
  return {
    date: `${part("year")}-${part("month")}-${part("day")}`,
    time: `${part("hour")}:${part("minute")}`,
  };
}

/** The moment at which the clock says this in a time zone. */
export function instantOf(date: string, time: string, zone: string): Date {
  const wanted = Date.parse(`${date}T${time}:00Z`);
  let instant = wanted;
  // The first round can be off by an hour on a day on which the clocks change.
  for (let round = 0; round < 2; round++) {
    const clock = clockIn(zone, new Date(instant));
    instant += wanted - Date.parse(`${clock.date}T${clock.time}:00Z`);
  }
  return new Date(instant);
}

/** The zone, or the one of this browser if it has none or one that nobody knows. */
export function knownZone(zone: string | null): string {
  const here = new Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (!zone) return here;
  try {
    return new Intl.DateTimeFormat("en", { timeZone: zone }).resolvedOptions().timeZone;
  } catch {
    return here;
  }
}

const USUAL = "09:00";

/** A time to begin with on a day: 9:00, or later if that has passed. `null`: the day is over. */
export function firstTime(date: string, zone: string, now: Date): string | null {
  const clock = clockIn(zone, now);
  if (date > clock.date || (date === clock.date && clock.time < "08:45")) return USUAL;
  if (date < clock.date) return null;
  // Room to read the text again, and then a full or a half hour.
  const soon = clockIn(zone, new Date(Math.ceil((now.getTime() + 900_000) / 1_800_000) * 1_800_000));
  return soon.date === date ? soon.time : null;
}
