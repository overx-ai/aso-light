import { expect, it } from "vitest";
import { gapRank } from "@/lib/gapRank";

it.each([
  [{ checked: true, rank: 12 }, "#12"],
  [{ checked: true, rank: null }, "unranked"],
  [{ checked: false, rank: null }, "not checked"],
])("%o reads %s", (cell, text) => {
  expect(gapRank(cell)).toBe(text);
});
