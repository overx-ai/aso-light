import { describe, expect, it, vi } from "vitest";

import { answerConfirm, confirmAction } from "@/lib/confirm";
import { forceSkipped, offerForce } from "@/lib/forceSkipped";
import type { PriceApplyResponse, PriceApplySkippedItem } from "@/types";

const skip = (territory_code: string, diff_percent: number | null = -60): PriceApplySkippedItem => ({
  territory_code,
  reason: `reason ${territory_code}`,
  current_price: 9.99,
  new_price: 3.99,
  diff_percent,
});
const answer = (...skipped_items: PriceApplySkippedItem[]): PriceApplyResponse => ({
  applied: 1,
  failed: 0,
  skipped: skipped_items.length,
  errors: [],
  skipped_items,
});
const sent = {
  items: ["DE", "FR", "US"].map((territory_code) => ({ territory_code, price_point_id: `p-${territory_code}` })),
  intro_offer: { duration: "ONE_MONTH" as const, number_of_periods: 1 },
  source_config: null,
};

describe("forceSkipped", () => {
  it("offers only the skipped prices again, with force and without the free trial", () => {
    const offer = forceSkipped(answer(skip("DE")), sent);

    expect(offer?.data).toEqual({
      items: [{ territory_code: "DE", price_point_id: "p-DE", force: true }],
      source_config: null,
    });
    expect(offer?.list).toBe("DE: 9.99 → 3.99. reason DE");
  });

  it("names every country it would force", () => {
    const codes = Array.from({ length: 30 }, (_, i) => `C${i}`);
    const items = codes.map((territory_code) => ({ territory_code, price_point_id: "p" }));

    expect(forceSkipped(answer(...codes.map((c) => skip(c))), { items })?.list.split("\n")).toHaveLength(30);
  });

  it("offers nothing when nothing was skipped or force cannot help", () => {
    expect(forceSkipped(answer(), sent)).toBeNull();
    expect(forceSkipped(answer(skip("DE", null)), sent)).toBeNull();
  });
});

describe("offerForce", () => {
  it("does not take over a question that is already open", () => {
    const onConfirm = vi.fn();
    const apply = vi.fn();
    confirmAction({ title: "Delete", message: "Delete it?", onConfirm });
    offerForce("Pro", answer(skip("DE")), sent, apply);
    answerConfirm(true);

    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(apply).not.toHaveBeenCalled();
  });
});
