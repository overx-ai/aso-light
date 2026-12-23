import type { AsoIssueOut } from "@/types";

export function issueKey(issue: AsoIssueOut): string {
  return [issue.code, issue.locale, issue.field, issue.message].join("|");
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
