import { describe, expect, it } from "vitest";

import { parseKeywordImport } from "./keywordImport";

describe("parseKeywordImport", () => {
  it("reads a comma- or line-separated list once per keyword", () => {
    const { rows } = parseKeywordImport("sleep timer, yoga\nYoga\n\n  white noise ;", "DE");
    expect(rows).toEqual(
      ["sleep timer", "yoga", "white noise"].map((keyword) => ({ keyword, store: "DE" })),
    );
  });

  it("reads a table with the column names of other tools", () => {
    const csv =
      '\uFEFFKeyword,Store,Popularity,Current Ranking,Last Update\r\n' +
      '"sleep, deep",us,40,1000,2026-12-01T10:00:00Z\r\n' +
      "yoga,,,#7,\r\n\r\n";
    expect(parseKeywordImport(csv, "GB")).toEqual({
      rows: [
        {
          keyword: "sleep, deep",
          store: "us",
          popularity: 40,
          rank: 1000,
          recorded_at: "2026-12-01T10:00:00.000Z",
        },
        { keyword: "yoga", store: "GB", rank: 7 },
      ],
      unreadable: [],
    });
  });

  it("names the lines whose numbers or dates it cannot read", () => {
    const tsv = "keyword\trank\tdate\nyoga\tfirst\t\ncalm\t3\tyesterday\nfocus\t3\t2026-12-01\nrest\t3\t01.12.2026";
    const { rows, unreadable } = parseKeywordImport(tsv, "US");
    expect(rows.map((r) => r.keyword)).toEqual(["focus"]);
    expect(unreadable).toEqual([2, 3, 5]);
  });

  it("keeps the columns in place when the first one has no name", () => {
    const { rows, unreadable } = parseKeywordImport("\n\tkeyword\trank\n0\tyoga\t4\n1\tcalm\t-", "US");
    expect(rows).toEqual([{ keyword: "yoga", store: "US", rank: 4 }]);
    expect(unreadable).toEqual([4]);
  });
});
