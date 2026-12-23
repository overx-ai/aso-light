import { describe, expect, it } from "vitest";

import {
  failedStepCount,
  findUnfinishedOperation,
  retryLabel,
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
  scope: {
    localizations: true,
    price_schedule: true,
    intro_offers: true,
    screenshot: true,
    auto_archive: false,
    group_availability: true,
  },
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
