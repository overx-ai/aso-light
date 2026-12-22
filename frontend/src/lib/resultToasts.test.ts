import { describe, expect, it } from "vitest";

import {
  availabilityUpdateToast,
  localizationSaveToast,
  priceApplyToast,
} from "@/lib/resultToasts";
import type { BulkLocalizationResponse, PriceApplyResponse } from "@/types";

const saved: BulkLocalizationResponse = {
  created: 2,
  updated: 1,
  localizations: [],
  failed: 0,
  errors: [],
};

const applied: PriceApplyResponse = {
  applied: 175,
  failed: 0,
  skipped: 0,
  errors: [],
  skipped_items: [],
};

describe("localizationSaveToast", () => {
  it("warns and lists the errors when a locale failed", () => {
    const toast = localizationSaveToast({
      ...saved,
      failed: 1,
      errors: ["ja: name is too long"],
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("ja: name is too long");
  });

  it("is green when nothing failed", () => {
    expect(localizationSaveToast(saved).color).toBe("green");
  });
});

describe("priceApplyToast", () => {
  it("warns with the intro offer error when the free trial failed", () => {
    const toast = priceApplyToast({
      ...applied,
      intro_offer_failed: 3,
      intro_offer_error: "3 of 175 intro offers failed",
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("3 of 175 intro offers failed");
  });

  it("falls back to the failed count when the intro offer error is empty", () => {
    const toast = priceApplyToast({
      ...applied,
      intro_offer_failed: 2,
      intro_offer_error: "",
    });
    expect(toast.message).toContain("Free trial: 2 territories failed.");
  });

  it("is green when everything applied", () => {
    expect(priceApplyToast({ ...applied, intro_offer_synced: true }).color).toBe(
      "green",
    );
  });
});

describe("availabilityUpdateToast", () => {
  it("warns and names each territory Apple did not change", () => {
    const toast = availabilityUpdateToast({
      available_in_new_territories: true,
      territories: [],
      failed_territories: [
        { territory_code: "DE", territory_name: "Germany", reason: "Locked" },
      ],
      china_compliance: null,
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("1 not changed: Germany: Locked");
  });
});
