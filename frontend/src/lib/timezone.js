function partsInZone(date, timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(date);
  const values = Object.fromEntries(
    parts.filter((part) => part.type !== "literal").map((part) => [part.type, part.value]),
  );
  return {
    year: Number(values.year),
    month: Number(values.month),
    day: Number(values.day),
    hour: Number(values.hour),
    minute: Number(values.minute),
    second: Number(values.second),
  };
}

function utcTimestamp(parts) {
  return Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second,
  );
}

export function formatUtcForZone(isoUtc, timeZone) {
  const date = new Date(isoUtc);
  if (Number.isNaN(date.getTime())) return "";
  const parts = partsInZone(date, timeZone);
  const pad = (value) => String(value).padStart(2, "0");
  return `${parts.year}-${pad(parts.month)}-${pad(parts.day)}T${pad(parts.hour)}:${pad(parts.minute)}`;
}

export function zonedDateTimeToUtc(dateTimeLocal, timeZone) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(dateTimeLocal);
  if (!match) throw new Error("Deadline must be a valid local date and time.");

  const wanted = {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
    hour: Number(match[4]),
    minute: Number(match[5]),
    second: Number(match[6] || 0),
  };
  let guess = new Date(utcTimestamp(wanted));

  for (let iteration = 0; iteration < 3; iteration += 1) {
    const represented = partsInZone(guess, timeZone);
    const difference = utcTimestamp(wanted) - utcTimestamp(represented);
    if (difference === 0) break;
    guess = new Date(guess.getTime() + difference);
  }

  const represented = partsInZone(guess, timeZone);
  if (
    represented.year !== wanted.year ||
    represented.month !== wanted.month ||
    represented.day !== wanted.day ||
    represented.hour !== wanted.hour ||
    represented.minute !== wanted.minute ||
    represented.second !== wanted.second
  ) {
    throw new Error("Deadline is ambiguous or does not exist in the configured timezone.");
  }
  return guess.toISOString();
}
