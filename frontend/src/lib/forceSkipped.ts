import { confirmAction } from "@/lib/confirm";
import type { PriceApplyRequest, PriceApplyResponse } from "@/types";

/** The skipped prices as a new request, and a list naming every one of them. */
export function forceSkipped(
  result: PriceApplyResponse,
  sent: PriceApplyRequest,
): { data: PriceApplyRequest; list: string } | null {
  // Without a percentage the current price is unknown, and `force` does not help.
  const skipped = result.skipped_items.filter((s) => s.diff_percent !== null);
  if (skipped.length === 0) return null;
  const codes = new Set(skipped.map((s) => s.territory_code));
  return {
    data: {
      items: sent.items
        .filter((item) => codes.has(item.territory_code))
        .map((item) => ({ ...item, force: true })),
      source_config: sent.source_config,
    },
    list: skipped
      .map((s) => `${s.territory_code}: ${s.current_price} → ${s.new_price}. ${s.reason}`)
      .join("\n"),
  };
}

export function offerForce(
  product: string,
  result: PriceApplyResponse,
  sent: PriceApplyRequest,
  apply: (data: PriceApplyRequest) => void,
): void {
  const offer = forceSkipped(result, sent);
  if (!offer) return;
  confirmAction({
    title: "Apply skipped prices anyway?",
    message: `These prices of ${product} were not sent:\n${offer.list}`,
    confirmLabel: `Apply ${offer.data.items.length} price(s)`,
    destructive: true,
    onConfirm: () => apply(offer.data),
  });
}
