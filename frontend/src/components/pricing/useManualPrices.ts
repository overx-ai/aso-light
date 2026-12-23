import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { notifications } from "@mantine/notifications";
import { errorToast } from "@/lib/hooks";
import {
  forcedCodes,
  manualItem,
  matchImportedPrices,
  mergeManual,
  priceImportToast,
  type CurrentPrice,
} from "@/lib/manualPrices";
import type {
  PriceImportResponse,
  PricePreviewItem,
  PriceResolveResponse,
} from "@/types";

interface ManualPricesOptions {
  /** The selected product. Another one starts without typed prices and forced territories. */
  productId: string | null;
  prices: { territory_code: string; territory_name: string; customer_price: number }[];
  previewItems: PricePreviewItem[];
  clearPreview: () => void;
  resolve: (territoryCode: string, price: number) => Promise<PriceResolveResponse>;
}

function toggled(codes: Set<string>, code: string): Set<string> {
  const next = new Set(codes);
  if (!next.delete(code)) next.add(code);
  return next;
}

/** Prices the user typed or imported, on top of a calculated preview. */
export function useManualPrices({
  productId,
  prices,
  previewItems,
  clearPreview,
  resolve,
}: ManualPricesOptions) {
  const [manualTerritories, setManualTerritories] = useState<Set<string>>(new Set());
  const [manualItems, setManualItems] = useState<Map<string, PricePreviewItem>>(new Map());
  const [forced, setForced] = useState<Map<string, string | null>>(new Map());

  // Answers that arrive after the product changed carry price ids of the old one.
  const shownProduct = useRef(productId);

  const discard = useCallback(() => {
    clearPreview();
    setManualTerritories(new Set());
    setManualItems(new Map());
    setForced(new Map());
  }, [clearPreview]);

  useEffect(() => {
    shownProduct.current = productId;
    discard();
  }, [productId, discard]);

  const currentPrice = (code: string): CurrentPrice | undefined => {
    const stored = prices.find((p) => p.territory_code === code);
    if (stored) return { name: stored.territory_name, price: stored.customer_price };
    const suggested = previewItems.find((i) => i.territory_code === code);
    return suggested && { name: suggested.territory_name, price: suggested.current_price };
  };

  const onToggleManual = (code: string) => {
    setManualTerritories((prev) => toggled(prev, code));
    setManualItems((prev) => {
      const next = new Map(prev);
      next.delete(code);
      return next;
    });
  };

  const onManualPriceChange = async (code: string, price: number) => {
    try {
      const resolved = await resolve(code, price);
      if (shownProduct.current !== productId) return;
      setManualItems((prev) =>
        new Map(prev).set(code, manualItem(currentPrice(code), resolved)),
      );
    } catch (error) {
      errorToast("Price not set", "Could not find Apple's nearest price.")(error);
    }
  };

  /** An apply that ends after another product was selected must not drop the prices waiting there. */
  const discardApplied = useCallback(
    (appliedProduct: string) => {
      if (shownProduct.current === appliedProduct) discard();
    },
    [discard],
  );

  /** Replaces whatever was pending, so that only prices of the file can be applied. */
  const onImport = async ({ items, skipped }: PriceImportResponse) => {
    const match = await matchImportedPrices(items, currentPrice, resolve);
    if (shownProduct.current !== productId) return;
    discard();
    setManualItems(new Map(match.changes.map((item) => [item.territory_code, item])));
    setManualTerritories(new Set(match.changes.map((item) => item.territory_code)));
    const toast = priceImportToast(match, skipped);
    notifications.show({ ...toast, autoClose: toast.color === "green" });
  };

  // An answer can arrive after its price was unpinned or discarded; only pinned prices count.
  const mergedPreviewItems = useMemo(
    () =>
      mergeManual(
        previewItems,
        new Map([...manualItems].filter(([code]) => manualTerritories.has(code))),
      ),
    [previewItems, manualItems, manualTerritories],
  );

  const forcedTerritories = useMemo(
    () => forcedCodes(forced, mergedPreviewItems),
    [forced, mergedPreviewItems],
  );

  const onToggleForce = (code: string) =>
    setForced((prev) => {
      const next = new Map(prev);
      const item = mergedPreviewItems?.find((i) => i.territory_code === code);
      if (forcedTerritories.has(code)) next.delete(code);
      else if (item) next.set(code, item.price_point_id);
      return next;
    });

  return {
    mergedPreviewItems,
    discard,
    discardApplied,
    onImport,
    grid: {
      manualTerritories,
      onToggleManual,
      onManualPriceChange,
      forcedTerritories,
      onToggleForce,
    },
  };
}
