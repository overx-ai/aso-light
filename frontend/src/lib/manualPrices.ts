import type { ResultToast } from "@/lib/resultToasts";
import type {
  PriceImportItem,
  PricePreviewItem,
  PriceResolveResponse,
} from "@/types";

// Mirrors backend SAFETY_BAND_PCT (app/api/v1/pricing.py).
const SAFETY_BAND_PCT = 50;
const MAX_LISTED_CODES = 8;

export type CurrentPrice = { name: string; price: number | null };

/** A typed or imported price as a row of the price table, at Apple's nearest price. */
export function manualItem(
  current: CurrentPrice | undefined,
  resolved: PriceResolveResponse,
): PricePreviewItem {
  const price = current?.price ?? null;
  const diffPercent =
    price && price > 0
      ? Math.round(((resolved.customer_price - price) / price) * 10000) / 100
      : null;
  return {
    territory_code: resolved.territory_code,
    territory_name: current?.name ?? resolved.territory_code,
    currency_code: resolved.currency_code,
    current_price: price,
    suggested_price: resolved.customer_price,
    nearest_apple_price: resolved.customer_price,
    price_point_id: resolved.price_point_id,
    diff_percent: diffPercent,
    would_be_skipped:
      diffPercent !== null && Math.abs(diffPercent) > SAFETY_BAND_PCT,
  };
}

export function mergeManual(
  previewItems: PricePreviewItem[],
  manual: Map<string, PricePreviewItem>,
): PricePreviewItem[] | null {
  const merged = new Map(previewItems.map((i) => [i.territory_code, i]));
  for (const [code, item] of manual) merged.set(code, item);
  return merged.size > 0 ? [...merged.values()] : null;
}

/** Territories beyond the limit and still at the price they were forced for. `forced` holds that price point by territory. */
export function forcedCodes(
  forced: Map<string, string | null>,
  items: PricePreviewItem[] | null,
): Set<string> {
  return new Set(
    (items ?? [])
      .filter((i) => i.would_be_skipped && forced.get(i.territory_code) === i.price_point_id)
      .map((i) => i.territory_code),
  );
}

export interface ImportMatch {
  changes: PricePreviewItem[];
  /** Changes whose price in the file is not one of Apple's prices. */
  rounded: number;
  unchanged: number;
  otherCurrency: string[];
  noTiers: string[];
}

export async function matchImportedPrices(
  items: PriceImportItem[],
  currentPrice: (code: string) => CurrentPrice | undefined,
  resolve: (code: string, price: number) => Promise<PriceResolveResponse>,
): Promise<ImportMatch> {
  const match: ImportMatch = {
    changes: [],
    rounded: 0,
    unchanged: 0,
    otherCurrency: [],
    noTiers: [],
  };
  await Promise.all(
    items.map(async (item) => {
      const code = item.territory_code;
      const current = currentPrice(code);
      if (current?.price === item.customer_price) {
        match.unchanged += 1;
        return;
      }
      let resolved: PriceResolveResponse;
      try {
        resolved = await resolve(code, item.customer_price);
      } catch {
        match.noTiers.push(code);
        return;
      }
      if (!resolved.currency_code) {
        match.noTiers.push(code);
      } else if (item.currency_code && item.currency_code !== resolved.currency_code) {
        match.otherCurrency.push(code);
      } else if (current?.price === resolved.customer_price) {
        match.unchanged += 1;
      } else {
        match.changes.push(manualItem(current, resolved));
        if (resolved.customer_price !== item.customer_price) match.rounded += 1;
      }
    }),
  );
  return match;
}

function listCodes(codes: string[]): string {
  const shown = [...codes].sort().slice(0, MAX_LISTED_CODES).join(", ");
  const rest = codes.length - MAX_LISTED_CODES;
  return rest > 0 ? `${shown} and ${rest} more` : shown;
}

export function priceImportToast(
  match: ImportMatch,
  unreadable: string[],
): ResultToast {
  const { changes, rounded, unchanged, otherCurrency, noTiers } = match;
  const leftOut = unreadable.length + otherCurrency.length + noTiers.length;
  const parts = [
    changes.length > 0
      ? `${changes.length} new price(s) are in the table. Nothing is sent until you click "Apply to App Store".`
      : "No price to change.",
    rounded > 0 && `${rounded} moved to Apple's nearest price.`,
    unchanged > 0 && `${unchanged} already match.`,
    unreadable.length > 0 && `No usable price in the file: ${listCodes(unreadable)}.`,
    otherCurrency.length > 0 && `Apple uses another currency: ${listCodes(otherCurrency)}.`,
    noTiers.length > 0 &&
      `Apple's prices are not loaded: ${listCodes(noTiers)}. Sync price tiers and import again.`,
  ];
  return {
    title: leftOut > 0 ? "File read, some rows left out" : "File read",
    message: parts.filter(Boolean).join(" "),
    color: leftOut > 0 || changes.length === 0 ? "yellow" : "green",
  };
}
