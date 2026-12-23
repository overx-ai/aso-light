import { describe, expect, it } from "vitest";

import {
  forcedCodes,
  manualItem,
  matchImportedPrices,
  mergeManual,
  priceImportToast,
} from "@/lib/manualPrices";
import type { PriceImportItem, PriceResolveResponse } from "@/types";

const current = new Map([
  ["DE", { name: "Germany", price: 4.99 }],
  ["FR", { name: "France", price: 4.99 }],
  ["IT", { name: "Italy", price: 4.99 }],
  ["JP", { name: "Japan", price: 600 }],
]);

const row = (code: string, price: number, currency = "EUR"): PriceImportItem => ({
  territory_code: code,
  currency_code: currency,
  customer_price: price,
});

const asked: string[] = [];
const resolve = async (code: string, price: number): Promise<PriceResolveResponse> => {
  asked.push(code);
  if (code === "XX") throw new Error("404");
  return {
    territory_code: code,
    currency_code: { JP: "JPY", PT: "" }[code] ?? "EUR",
    customer_price: Math.floor(price) + 0.99,
    proceeds: 1,
    price_point_id: `pp-${code}`,
  };
};

describe("matchImportedPrices", () => {
  it("keeps only real changes and names what it leaves out", async () => {
    const match = await matchImportedPrices(
      [
        row("DE", 4.99),
        row("FR", 5.5),
        row("IT", 4.5),
        row("JP", 700, "USD"),
        row("XX", 1),
        row("PT", 2),
        row("ES", 2.99),
      ],
      (code) => current.get(code),
      resolve,
    );

    expect(asked).not.toContain("DE");
    expect(match.changes.map((c) => [c.territory_code, c.nearest_apple_price, c.current_price])).toEqual([
      ["FR", 5.99, 4.99],
      ["ES", 2.99, null],
    ]);
    expect(match).toMatchObject({
      rounded: 1, unchanged: 2, otherCurrency: ["JP"], noTiers: ["XX", "PT"],
    });
    const toast = priceImportToast(match, ["PL"]);
    expect(toast.color).toBe("yellow");
    for (const text of ["2 new price(s)", "Nothing is sent", "PL", "JP", "XX", "Sync price tiers"]) {
      expect(toast.message).toContain(text);
    }
  });

  it("never claims success for a file that changes nothing", async () => {
    const match = await matchImportedPrices([row("DE", 4.99)], (c) => current.get(c), resolve);

    expect(priceImportToast(match, [])).toEqual({
      title: "File read", message: "No price to change. 1 already match.", color: "yellow",
    });
  });
});

it("marks a price beyond the safety limit and leaves a first price unmarked", async () => {
  const resolved = await resolve("DE", 9);

  expect(manualItem(current.get("DE"), resolved)).toMatchObject({ diff_percent: 100.2, would_be_skipped: true });
  expect(manualItem(undefined, resolved)).toMatchObject({ diff_percent: null, would_be_skipped: false });
});

it("puts a typed price in place of the suggestion", async () => {
  const suggested = manualItem(current.get("DE"), await resolve("DE", 5));
  const typed = manualItem(current.get("DE"), await resolve("DE", 6));

  expect(mergeManual([suggested], new Map([["DE", typed]]))).toEqual([typed]);
  expect(mergeManual([], new Map())).toBeNull();
});

it("keeps a force only for the price it was given for", async () => {
  const item = manualItem(current.get("DE"), await resolve("DE", 9));
  const forced = new Map([["DE", item.price_point_id]]);

  expect([...forcedCodes(forced, [{ ...item }])]).toEqual(["DE"]);
  expect(forcedCodes(forced, [{ ...item, price_point_id: "pp-other" }]).size).toBe(0);
  expect(forcedCodes(forced, [{ ...item, would_be_skipped: false }]).size).toBe(0);
  expect(forcedCodes(forced, null).size).toBe(0);
});
