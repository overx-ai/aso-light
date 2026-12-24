import { describe, expect, it } from "vitest";

import {
  appSyncToast,
  asaSyncToast,
  availabilityUpdateToast,
  freeTrialToast,
  localizationSaveToast,
  priceApplyToast,
  priceTierSyncToast,
  rankingsRefreshToast,
} from "@/lib/resultToasts";
import type { ProductTextsResult } from "@/lib/productTexts";
import type { PriceApplyResponse } from "@/types";

const saved: ProductTextsResult = {
  created: 2,
  updated: 1,
  localizations: [],
  failed: 0,
  errors: [],
  deleted: 0,
  notDeleted: [],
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

  it("warns with the reason when a language was not deleted", () => {
    const toast = localizationSaveToast({ ...saved, deleted: 1, notDeleted: ["ja: refused"] });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("deleted 1");
    expect(toast.message).toContain("1 not deleted: ja: refused");
  });

  it("is green when nothing failed", () => {
    expect(localizationSaveToast(saved).color).toBe("green");
  });
});

describe("rankingsRefreshToast", () => {
  it("warns with the count when some searches failed", () => {
    const toast = rankingsRefreshToast({ recorded: 4, failed: 2, remaining: 9 }, ["US", "DE"]);
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("Recorded 4 ranking(s) across US, DE.");
    expect(toast.message).toContain("2 App Store search(es) failed");
    expect(toast.message).toContain("9 search(es) are left");
  });

  it("is green when every search was answered", () => {
    expect(rankingsRefreshToast({ recorded: 4, failed: 0, remaining: 0 }).color).toBe("green");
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

  it("warns with the scheduled price changes that still apply", () => {
    const toast = priceApplyToast({ ...applied, notices: ["DE: still changes"] });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("DE: still changes");
  });

  it("names the skipped countries and the reasons", () => {
    const toast = priceApplyToast({
      ...applied,
      skipped: 1,
      skipped_items: [
        { territory_code: "DE", reason: "starts on 2027-03-01", current_price: 9.99, new_price: 3.99, diff_percent: -60 },
      ],
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("1 skipped: DE: starts on 2027-03-01");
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

describe("freeTrialToast", () => {
  const trialOnly = { ...applied, applied: 0 };

  it("says so when nothing changed", () => {
    const toast = freeTrialToast({
      ...trialOnly,
      intro_offer_synced: true,
      intro_offer_kept: 175,
    });
    expect(toast.color).toBe("green");
    expect(toast.message).toBe(
      "Nothing changed. 175 territories already had it.",
    );
  });

  it("names the territories left without a trial and the reason", () => {
    const toast = freeTrialToast({
      ...trialOnly,
      intro_offer_applied: 3,
      intro_offer_failed: 1,
      intro_offer_lost_territories: ["FR"],
      intro_offer_error: "Left without a free trial: FR (refused).",
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).toContain("Set in 3 territories.");
    expect(toast.message).toContain("FR (refused)");
    expect(toast.message).not.toContain("Nothing changed");
  });

  it("does not claim that nothing changed when an outcome is unconfirmed", () => {
    const toast = freeTrialToast({
      ...trialOnly,
      intro_offer_failed: 1,
      intro_offer_error: "Not confirmed, check in App Store Connect: FR (x).",
    });
    expect(toast.color).toBe("yellow");
    expect(toast.message).not.toContain("Nothing changed");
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
    expect(toast.message).toContain("1 failed: Germany: Locked");
  });
});

describe("sync toasts", () => {
  it("are green only when nothing failed", () => {
    const tiers = { price_points_total: 9, territories_synced: 175 };

    expect(appSyncToast({ synced: 8, apps: [], failures: [] }).color).toBe("green");
    expect(priceTierSyncToast({ ...tiers, territories_failed: 0, failure: null }).color).toBe("green");
    expect(asaSyncToast({ status: "done", error_log: [] }).color).toBe("green");

    const apps = appSyncToast({ synced: 0, apps: [], failures: ["Old key: Apple rejected it."] });
    expect([apps.color, apps.message]).toEqual(["yellow", expect.stringContaining("Old key: Apple rejected it.")]);
    const some = priceTierSyncToast({ ...tiers, territories_failed: 3, failure: "Rate limit" });
    expect([some.color, some.message]).toEqual(["yellow", expect.stringMatching(/3 failed.*Rate limit/)]);
    expect(asaSyncToast({ status: "partial", error_log: ["a: x", "b: y"] })).toMatchObject({
      color: "yellow", message: expect.stringMatching(/^2 part.*a: x$/),
    });
    expect(asaSyncToast({ status: "failed", error_log: ["sync: rejected"] })).toMatchObject({
      color: "red", message: "sync: rejected",
    });
  });
});
