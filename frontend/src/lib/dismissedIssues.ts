import type { AsoIssueOut } from "@/types";

export function issueKey(issue: AsoIssueOut): string {
  return [issue.code, issue.locale, issue.field, issue.message].join("|");
}

/** The stored list, or an empty one if the browser holds something else. */
export function parseDismissed(stored?: string): string[] {
  try {
    const value: unknown = JSON.parse(stored ?? "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

/** Only hints can be hidden, and one comes back as soon as its text changes. */
export function canDismiss(issue: AsoIssueOut): boolean {
  return issue.severity === "info";
}

export function visibleIssues(
  issues: AsoIssueOut[],
  dismissed: string[],
): AsoIssueOut[] {
  const hidden = new Set(dismissed);
  return issues.filter(
    (issue) => !canDismiss(issue) || !hidden.has(issueKey(issue)),
  );
}
