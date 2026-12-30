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

const DAY = 86_400_000;

/** How far the clock of a time zone is ahead of UTC at a moment, in milliseconds. */
function ahead(zone: string, at: number): number {
  const clock = clockIn(zone, new Date(at));
  return Date.parse(`${clock.date}T${clock.time}:00Z`) - at;
}

/**
 * The moment at which the clock says this in a time zone.
 *
 * On a day on which the clocks change, a time is missing or comes twice. A time that the clock
 * skips becomes as much later as the clock jumps: 2:30 is 3:30 then, on the same day. Of a time
 * that comes twice, it is the first.
 */
export function instantOf(date: string, time: string, zone: string): Date {
  const wanted = Date.parse(`${date}T${time}:00Z`);
  // No clock is a day away from UTC, so one of these is from before a change and one from after.
  const before = ahead(zone, wanted - DAY);
  const after = ahead(zone, wanted + DAY);
  const exact = [wanted - before, wanted - after].filter(
    (instant) => ahead(zone, instant) === wanted - instant,
  );
  return new Date(exact.length > 0 ? Math.min(...exact) : wanted - before);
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
