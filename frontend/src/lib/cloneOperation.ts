import type { CloneOperationOut, ClonePreviewResponse } from "@/types";

/** The "Update RevenueCat" box is shown only with a connection, so it counts only then. */
export function swapsRevenuecat(
  preview: Pick<ClonePreviewResponse, "revenuecat_connected"> | undefined,
  ticked: boolean,
): boolean {
  return !!preview?.revenuecat_connected && ticked;
}

export function failedStepCount(op: CloneOperationOut): number {
  return [...op.asc_steps, ...op.revenuecat_steps].filter(
    (s) => s.status === "failed" || s.status === "partial",
  ).length;
}

/** Why RevenueCat packages still point to the old product and what to do, or null when none do. */
export function packagesWaitingDetail(op: CloneOperationOut): string | null {
  const step = op.revenuecat_steps.find((s) => s.name === "attach_to_packages");
  return step?.status === "skipped" ? (step.detail ?? null) : null;
}

/** Why the archive the user asked for has not run yet. An IAP is never archived, so it never waits. */
function archiveWaitingDetail(op: CloneOperationOut): string | null {
  if (op.source_kind !== "subscription" || op.status !== "partial") return null;
  const step = op.asc_steps.find((s) => s.name === "archive_source");
  return step?.status === "skipped" ? (step.detail ?? null) : null;
}

/** The clone raised an error after the new product existed, so a retry can go on from there. */
function brokeOff(op: CloneOperationOut): boolean {
  return op.status === "failed" && !!op.target_asc_id;
}

/** What a retry would do, or null when nothing is left to retry. */
export function retryLabel(op: CloneOperationOut): string | null {
  const failed = failedStepCount(op);
  if (failed > 0) return `Retry ${failed} unfinished step(s)`;
  const packages = packagesWaitingDetail(op);
  if (archiveWaitingDetail(op)) {
    return packages
      ? "Retry: switch packages, take the old product off sale"
      : "Retry taking the old product off sale";
  }
  if (packages) return "Retry the package switch";
  return brokeOff(op) ? "Retry" : null;
}

export function unfinishedSummary(op: CloneOperationOut): string {
  if (brokeOff(op) && op.error_log[0]) return op.error_log[0];
  const failed = failedStepCount(op);
  const archive = failed > 0 ? null : archiveWaitingDetail(op);
  return (
    [packagesWaitingDetail(op), archive && `The old product is still on sale: ${archive}.`]
      .filter(Boolean)
      .join(" ") || `${failed} step(s) did not complete.`
  );
}

function ofSource(
  ops: CloneOperationOut[],
  kind: CloneOperationOut["source_kind"],
  sourceId: string,
): CloneOperationOut[] {
  return ops.filter(
    (op) => op.source_kind === kind && String(op.source_local_id) === sourceId,
  );
}

/** The clone that already made `productId`, or that has not reported back. `ops` is newest first. */
export function earlierClone(
  ops: CloneOperationOut[],
  kind: CloneOperationOut["source_kind"],
  sourceId: string,
  productId: string,
  afterId = 0,
): CloneOperationOut | undefined {
  const newest = ofSource(ops, kind, sourceId).find(
    (op) => op.target_product_id === productId,
  );
  return newest &&
    newest.id > afterId &&
    ["done", "running", "pending"].includes(newest.status)
    ? newest
    : undefined;
}

/**
 * `ops` is newest first: a retry replaces the older operations for the same new product, unless
 * it failed before it reached that product. Then the older one is still the one to finish.
 */
export function findUnfinishedOperation(
  ops: CloneOperationOut[],
  kind: CloneOperationOut["source_kind"],
  sourceId: string,
): CloneOperationOut | undefined {
  const own = ofSource(ops, kind, sourceId);
  return own.find(
    (op, i) =>
      (op.status === "partial" || brokeOff(op)) &&
      !own
        .slice(0, i)
        .some(
          (newer) =>
            newer.target_product_id === op.target_product_id &&
            (newer.status !== "failed" || !!newer.target_asc_id),
        ),
  );
}
