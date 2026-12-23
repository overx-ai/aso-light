import { describe, expect, it } from "vitest";

import { issueKey, parseDismissed, visibleIssues } from "@/lib/dismissedIssues";
import type { AsoIssueOut } from "@/types";

const issue = (over: Partial<AsoIssueOut> = {}): AsoIssueOut => ({
  severity: "info",
  locale: "es-MX",
  field: "keywords",
  code: "kw-repeated-locale",
  message: "repeats: yoga",
  suggestion: null,
  ...over,
});

describe("parseDismissed", () => {
  it("survives a broken stored value", () => {
    expect(["{}", "null", "x", undefined].map(parseDismissed)).toEqual([
      [], [], [], [],
    ]);
    expect(parseDismissed('["a"]')).toEqual(["a"]);
  });
});

describe("visibleIssues", () => {
  it("hides a dismissed hint until its text changes", () => {
    const dismissed = [issueKey(issue())];
    const changed = issue({ message: "repeats: yoga, calm" });
    expect(visibleIssues([issue(), changed], dismissed)).toEqual([changed]);
  });

  it("never hides an error or a warning", () => {
    const error = issue({ severity: "error" });
    expect(visibleIssues([error], [issueKey(error)])).toEqual([error]);
  });
});
