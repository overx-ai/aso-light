import type { KeywordTrackingResponse } from "@/types";

/** The App Store search answers with this many apps. */
export const SEARCH_DEPTH = 200;

export type MoverFilter = "all" | "up" | "down";

type RankedRow = Pick<
  KeywordTrackingResponse,
  "latest_rank" | "rank_change" | "movement"
>;

/** Places won (or lost, below 0) since the check before. An app that left the results counts as the biggest loss. */
function placesMoved(row: RankedRow): number {
  if (row.movement === "entered")
    return SEARCH_DEPTH + 1 - (row.latest_rank ?? SEARCH_DEPTH);
  if (row.movement === "left") return -SEARCH_DEPTH;
  return row.rank_change ?? 0;
}

export function movers<Row extends RankedRow>(
  rows: Row[],
  filter: MoverFilter,
): Row[] {
  if (filter === "all") return rows;
  const direction = filter === "up" ? 1 : -1;
  return rows
    .filter((row) => placesMoved(row) * direction > 0)
    .sort((a, b) => (placesMoved(b) - placesMoved(a)) * direction);
}
