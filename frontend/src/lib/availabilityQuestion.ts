import type { TerritoryAvailability } from "@/types";

const MAX_NAMED = 5;

const countries = (n: number) => `${n} ${n === 1 ? "country" : "countries"}`;

/** What to ask before a save, or null when it turns no country off. */
export function availabilityQuestion(
  territories: Omit<TerritoryAvailability, "preorder_enabled">[],
  disabled: Set<string>,
): string | null {
  const turnedOff = territories
    .filter((t) => t.available && disabled.has(t.territory_code))
    .map((t) => t.territory_name);
  if (turnedOff.length === 0) return null;

  const named = turnedOff.slice(0, MAX_NAMED).join(", ");
  const rest = turnedOff.length - MAX_NAMED;
  const list = rest > 0 ? `${named} and ${rest} more` : named;
  return `Turn off ${countries(turnedOff.length)}: ${list}? New customers there can no longer get the app. It stays on sale in ${countries(territories.length - disabled.size)}.`;
}
