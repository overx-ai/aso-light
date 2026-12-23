import type { QueryClient, QueryKey } from "@tanstack/react-query";

import type { TerritoryAvailability } from "@/types";

type TerritoryState = Pick<
  TerritoryAvailability,
  "territory_code" | "available"
>;

/**
 * A form that keeps only what the user changed, and lays it over the server data while
 * rendering, cannot lose an edit to a refetch or save an outdated value.
 */

/** The edits left after a save: those made or changed since `sent` was captured. */
export function dropSaved<E extends object>(edits: E, sent: E): E {
  const sentValues = new Map<string, unknown>(Object.entries(sent));
  return Object.fromEntries(
    Object.entries(edits).filter(
      ([key, value]) => sentValues.get(key) !== value,
    ),
  ) as E;
}

/**
 * Shows what a save returned without another request, which could fail or be out of date.
 * A refetch that is still running started before the save, so its answer must not land.
 */
export async function storeSaved(
  queryClient: QueryClient,
  queryKey: QueryKey,
  saved: object | null,
): Promise<void> {
  await queryClient.cancelQueries({ queryKey, exact: true });
  queryClient.setQueryData(queryKey, saved);
}

/** `edits` maps a territory code to the availability the user chose. */
export function disabledCodes(
  territories: TerritoryState[],
  edits: Record<string, boolean>,
): Set<string> {
  return new Set(
    territories
      .filter((t) => !(edits[t.territory_code] ?? t.available))
      .map((t) => t.territory_code),
  );
}

/** The switches a save did not bring about: refused by Apple, or made since. */
export function unsavedSwitches(
  saved: TerritoryState[],
  edits: Record<string, boolean>,
): Record<string, boolean> {
  return Object.fromEntries(
    saved
      .filter((t) => (edits[t.territory_code] ?? t.available) !== t.available)
      .map((t) => [t.territory_code, !t.available]),
  );
}

/** The user's choice among the locales still missing; the first `max` until they choose. */
export function chosenLocales(
  missing: string[],
  choice: string[] | null,
  max: number,
): string[] {
  if (choice === null) return missing.slice(0, max);
  return choice.filter((locale) => missing.includes(locale));
}
