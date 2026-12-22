import type { CloneOperationOut } from "@/types";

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

/** `ops` is newest first: a retry replaces the older operations for the same new product. */
export function findUnfinishedOperation(
  ops: CloneOperationOut[],
  kind: CloneOperationOut["source_kind"],
  sourceId: string,
): CloneOperationOut | undefined {
  const own = ops.filter(
    (op) => op.source_kind === kind && String(op.source_local_id) === sourceId,
  );
  return own.find(
    (op, i) =>
      op.status === "partial" &&
      !own
        .slice(0, i)
        .some((newer) => newer.target_product_id === op.target_product_id),
  );
}
