/**
 * A form that keeps only what the user changed, and lays it over the server data while
 * rendering, cannot lose an edit to a refetch or save an outdated value.
 */

/** The edits left after a save: those made or changed since `sent` was captured. */
export function dropSaved<E extends object>(edits: E, sent: E): E {
  return Object.fromEntries(
    Object.entries(edits).filter(
      ([key, value]) =>
        !(key in sent) || (sent as Record<string, unknown>)[key] !== value,
    ),
  ) as E;
}

/** `edits` maps a territory code to the availability the user chose. */
export function disabledCodes(
  territories: { territory_code: string; available: boolean }[],
  edits: Record<string, boolean>,
): Set<string> {
  return new Set(
    territories
      .filter((t) => !(edits[t.territory_code] ?? t.available))
      .map((t) => t.territory_code),
  );
}
