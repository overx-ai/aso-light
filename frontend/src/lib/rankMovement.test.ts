import { describe, expect, it } from "vitest";

import { movers } from "@/lib/rankMovement";

const row = (
  id: string,
  latest_rank: number | null,
  rank_change: number | null,
  movement: "entered" | "left" | null = null,
) => ({ id, latest_rank, rank_change, movement });

const rows = [
  row("unchanged", 5, 0),
  row("up 3", 10, 3),
  row("entered at 40", 40, null, "entered"),
  row("down 7", 20, -7),
  row("left", null, null, "left"),
  row("never checked", null, null),
];
const ids = (list: { id: string }[]) => list.map((r) => r.id);

describe("movers", () => {
  it("keeps every keyword in its order without a filter", () => {
    expect(movers(rows, "all")).toBe(rows);
  });

  it("puts the biggest move first", () => {
    expect(ids(movers(rows, "up"))).toEqual(["entered at 40", "up 3"]);
    expect(ids(movers(rows, "down"))).toEqual(["left", "down 7"]);
  });
});
