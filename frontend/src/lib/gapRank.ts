import type { GapCell } from "@/types";

export function gapRank({ checked, rank }: Pick<GapCell, "checked" | "rank">): string {
  if (rank !== null) return `#${rank}`;
  return checked ? "unranked" : "not checked";
}
