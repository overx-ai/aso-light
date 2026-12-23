import { describe, expect, it } from "vitest";
import type { Experiment } from "@/lib/experiment-hooks";
import { lifecycleStep, lifecycleToast } from "@/lib/experimentLifecycle";

const experiment = (state: string | null, start_date: string | null = null): Experiment => ({
  id: "e1",
  name: "Hero test",
  platform: "IOS",
  traffic_proportion: 40,
  state,
  start_date,
  end_date: null,
  review_required: null,
});

describe("lifecycleStep", () => {
  it.each([
    ["PREPARE_FOR_SUBMISSION", null, "WAITING_FOR_REVIEW"],
    ["READY_FOR_REVIEW", null, "WAITING_FOR_REVIEW"],
    ["REJECTED", null, "WAITING_FOR_REVIEW"],
    ["APPROVED", null, "STARTED"],
    ["APPROVED", "2026-12-01T00:00:00Z", "STOPPED"],
  ])("%s with start date %s offers %s", (state, startDate, next) => {
    expect(lifecycleStep(experiment(state, startDate))?.state).toBe(next);
  });

  it.each(["WAITING_FOR_REVIEW", "IN_REVIEW", "ACCEPTED", "STOPPED", "COMPLETED", null])(
    "%s offers nothing",
    (state) => {
      expect(lifecycleStep(experiment(state, "2026-12-01T00:00:00Z"))).toBeNull();
    },
  );

  it("says before a start which share of visitors will see a treatment", () => {
    const approved = experiment("APPROVED");
    const message = lifecycleStep(approved)?.message;
    expect(message).toContain("Hero test");
    expect(message).toContain("40% of your App Store visitors see a treatment");
    expect(lifecycleStep({ ...approved, traffic_proportion: null })?.message).toContain(
      "a share of your App Store visitors see a treatment",
    );
  });
});

describe("lifecycleToast", () => {
  it("names what happened for each step, and nothing for a plain edit", () => {
    expect(lifecycleToast("WAITING_FOR_REVIEW", "Hero test")?.title).toBe("Submitted for review");
    expect(lifecycleToast("STARTED", "Hero test")?.title).toBe("Experiment started");
    expect(lifecycleToast("STOPPED", "Hero test")?.title).toBe("Experiment stopped");
    expect(lifecycleToast(undefined, "Hero test")).toBeNull();
  });
});
