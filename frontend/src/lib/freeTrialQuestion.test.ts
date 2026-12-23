import { describe, expect, it } from "vitest";

import { freeTrialQuestion } from "@/lib/freeTrialQuestion";

describe("freeTrialQuestion", () => {
  it("names the length, the territories and what happens to existing offers", () => {
    expect(freeTrialQuestion("1 month", 175, true)).toBe(
      "Give new subscribers a free trial of 1 month in every territory that has a price (175 at the last price sync)? Existing offers are replaced unless they already match, and offers in territories without a price are removed. Offers that cannot be replaced safely stay unchanged.",
    );
  });

  it("leaves out a count it does not have and offers that do not exist", () => {
    const question =
      "Give new subscribers a free trial of 1 week in every territory that has a price?";
    expect(freeTrialQuestion("1 week", undefined, false)).toBe(question);
    expect(freeTrialQuestion("1 week", 0, false)).toBe(question);
  });
});
