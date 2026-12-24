import { describe, expect, it } from "vitest";

import {
  earlierClone,
  failedStepCount,
  findUnfinishedOperation,
  retryLabel,
  swapsRevenuecat,
  unfinishedSummary,
} from "@/lib/cloneOperation";
import type { CloneOperationOut } from "@/types";

const DEFAULTS: CloneOperationOut = {
  id: 1,
  app_id: 1,
  source_kind: "subscription",
  source_local_id: 7,
  source_product_id: "app.pro",
  target_product_id: "app.pro.v2",
  source_asc_id: "asc-old",
  target_asc_id: "asc-new",
  new_name: null,
  scope: {
    localizations: true,
    price_schedule: true,
    intro_offers: true,
    screenshot: true,
    auto_archive: false,
    group_availability: true,
  },
  swap_revenuecat: true,
  asc_steps: [],
  revenuecat_steps: [],
  status: "partial",
  error_log: [],
  created_at: "2026-12-22T00:00:00Z",
  completed_at: null,
};

const op = (over: Partial<CloneOperationOut>): CloneOperationOut => ({
  ...DEFAULTS,
  ...over,
});

const find = (ops: CloneOperationOut[]) =>
  findUnfinishedOperation(ops, "subscription", "7")?.id;

describe("findUnfinishedOperation", () => {
  it("ignores operations of another product or kind", () => {
    expect(
      find([op({ id: 3, source_local_id: 8 }), op({ id: 2, source_kind: "iap" }), op({})]),
    ).toBe(1);
  });

  it("finds nothing after a successful retry", () => {
    expect(find([op({ id: 2, status: "done" }), op({})])).toBeUndefined();
  });

  it("finds the retry that did not finish either", () => {
    expect(find([op({ id: 2 }), op({})])).toBe(2);
  });

  it("finds a clone that broke off after it made the new product", () => {
    const broken = op({ id: 2, status: "failed", error_log: ["Apple did not answer"] });
    expect(find([broken, op({})])).toBe(2);
    expect(retryLabel(broken)).toBe("Retry");
    expect(unfinishedSummary(broken)).toBe("Apple did not answer");
    // Without a new product there is nothing to finish: the form starts it again.
    expect(find([{ ...broken, target_asc_id: null }])).toBeUndefined();
  });

  it("still finds the operation whose retry failed before it reached the new product", () => {
    expect(find([op({ id: 2, status: "failed", target_asc_id: null }), op({})])).toBe(1);
  });
});

it("counts partial steps as unfinished, skipped ones not", () => {
  const steps = ["done", "partial", "failed", "skipped"].map((status) => ({
    name: status,
    status,
  }));
  expect(failedStepCount(op({ revenuecat_steps: steps as never }))).toBe(2);
});

describe("an operation whose archive waits for the monthly plan", () => {
  const archive = { name: "archive_source", status: "skipped", detail: "no plan yet" };
  const packages = { name: "attach_to_packages", status: "skipped", detail: "not approved" };
  const waiting = op({ asc_steps: [archive] as never });

  it("can be retried and says what the retry does", () => {
    expect(retryLabel(waiting)).toBe("Retry taking the old product off sale");
    expect(unfinishedSummary(waiting)).toBe("The old product is still on sale: no plan yet.");
  });

  it("names both when packages wait too", () => {
    const both = op({ ...waiting, revenuecat_steps: [packages] as never });
    expect(retryLabel(both)).toBe("Retry: switch packages, take the old product off sale");
  });

  it("does not apply to an IAP, which Apple cannot archive", () => {
    const iap = op({ ...waiting, source_kind: "iap", revenuecat_steps: [packages] as never });
    expect(retryLabel(iap)).toBe("Retry the package switch");
  });

  it("needs no retry once the operation is done", () => {
    expect(retryLabel(op({ ...waiting, status: "done" }))).toBeNull();
  });
});

describe("earlierClone", () => {
  const earlier = (over: Partial<CloneOperationOut>, productId = "app.pro.v2") =>
    earlierClone([op(over)], "subscription", "7", productId)?.id;

  it("finds the clone that already made this product", () => {
    expect(earlier({ status: "done" })).toBe(1);
  });

  it("finds one that has not reported back", () => {
    expect(earlier({ status: "running" })).toBe(1);
  });

  it("leaves another id, another product and an unfinished or failed clone alone", () => {
    expect(earlier({ status: "done" }, "app.pro.v3")).toBeUndefined();
    expect(earlier({ status: "done", source_local_id: 8 })).toBeUndefined();
    expect(earlier({ status: "partial" })).toBeUndefined();
    expect(earlier({ status: "failed" })).toBeUndefined();
  });

  it("counts only a later run next to an opened operation", () => {
    const ops = [op({ id: 2, status: "running" }), op({ status: "partial" })];
    const after = (id: number) =>
      earlierClone(ops, "subscription", "7", "app.pro.v2", id)?.id;
    expect(after(1)).toBe(2);
    expect(after(2)).toBeUndefined();
  });

  it("goes by the newest operation for the id", () => {
    const ops = [op({ id: 2, status: "partial" }), op({ status: "running" })];
    expect(earlierClone(ops, "subscription", "7", "app.pro.v2")).toBeUndefined();
  });
});

describe("swapsRevenuecat", () => {
  it("is off while the box is not on the screen", () => {
    expect(swapsRevenuecat(undefined, true)).toBe(false);
    expect(swapsRevenuecat({ revenuecat_connected: false }, true)).toBe(false);
  });

  it("follows the box when it is shown", () => {
    expect(swapsRevenuecat({ revenuecat_connected: true }, true)).toBe(true);
    expect(swapsRevenuecat({ revenuecat_connected: true }, false)).toBe(false);
  });
});
