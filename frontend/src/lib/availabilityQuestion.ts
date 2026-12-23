import type { TerritoryAvailability } from "@/types";

const MAX_NAMED = 5;

const countries = (n: number) => `${n} ${n === 1 ? "country" : "countries"}`;

/** What to ask before a save, or null when it turns no country off. */
export function availabilityQuestion(
  territories: Pick<
    TerritoryAvailability,
    "territory_code" | "territory_name" | "available"
  >[],
  disabled: Set<string>,
): string | null {
  const turnedOff = territories
    .filter((t) => t.available && disabled.has(t.territory_code))
    .map((t) => t.territory_name);
  if (turnedOff.length === 0) return null;

  // Apple may refuse a country that is being turned on, so only those on now count.
  const staying = territories.filter(
    (t) => t.available && !disabled.has(t.territory_code),
  ).length;
  const outcome =
    staying > 0
      ? `It stays on sale in ${countries(staying)}.`
      : "No country where it is on sale now stays on, so nothing is turned off until Apple has turned on a new one.";

  const named = turnedOff.slice(0, MAX_NAMED).join(", ");
  const rest = turnedOff.length - MAX_NAMED;
  const list = rest > 0 ? `${named} and ${rest} more` : named;
  return `Turn off ${countries(turnedOff.length)}: ${list}? New customers there can no longer get the app. ${outcome}`;
}
