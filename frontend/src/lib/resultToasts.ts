import type {
  AppAvailabilityResponse,
  BulkLocalizationResponse,
  PriceApplyResponse,
  RankingRefresh,
} from "@/types";

const MAX_LISTED_ERRORS = 3;

export type ResultToast = {
  title: string;
  message: string;
  color: "green" | "yellow";
};

function listErrors(errors: string[]): string {
  const shown = errors.slice(0, MAX_LISTED_ERRORS).join("; ");
  const rest = errors.length - MAX_LISTED_ERRORS;
  return rest > 0 ? `${shown} (+${rest} more)` : shown;
}

function toast(
  title: string,
  parts: (string | false)[],
  warn: boolean,
): ResultToast {
  return {
    title: warn ? `${title} with warnings` : title,
    message: parts.filter(Boolean).join(" "),
    color: warn ? "yellow" : "green",
  };
}

export function localizationSaveToast(
  result: BulkLocalizationResponse,
): ResultToast {
  return toast(
    "Localizations saved",
    [
      `Created ${result.created}, updated ${result.updated} localizations.`,
      result.failed > 0 && `${result.failed} failed:`,
      result.failed > 0 && listErrors(result.errors),
    ],
    result.failed > 0,
  );
}

export function priceApplyToast(result: PriceApplyResponse): ResultToast {
  const notices = result.notices ?? [];
  const introFailed =
    !!result.intro_offer_error || (result.intro_offer_failed ?? 0) > 0;
  return toast(
    "Prices applied",
    [
      `Applied ${result.applied} price(s) to App Store Connect.`,
      result.failed > 0 && `${result.failed} failed.`,
      result.skipped > 0 &&
        `${result.skipped} skipped (exceeded safety limit).`,
      result.errors.length > 0 && listErrors(result.errors),
      notices.length > 0 && listErrors(notices),
      introFailed &&
        `Free trial: ${
          result.intro_offer_error ||
          `${result.intro_offer_failed ?? 0} territories failed.`
        }`,
      !introFailed && !!result.intro_offer_synced && "Free trial applied.",
    ],
    result.failed > 0 ||
      result.skipped > 0 ||
      notices.length > 0 ||
      introFailed,
  );
}

/** For an apply that carries only a free trial, so there is no price count to show. */
export function freeTrialToast(result: PriceApplyResponse): ResultToast {
  const applied = result.intro_offer_applied ?? 0;
  const kept = result.intro_offer_kept ?? 0;
  const removed = result.intro_offer_removed ?? 0;
  const failed = result.intro_offer_failed ?? 0;
  const problem = result.intro_offer_error ?? "";
  return toast(
    "Free trial sync finished",
    [
      applied > 0 && `Set in ${applied} territories.`,
      removed > 0 &&
        `Removed from ${removed} territories that have no price.`,
      applied === 0 && removed === 0 && failed === 0 && "Nothing changed.",
      kept > 0 && `${kept} territories already had it.`,
      problem,
    ],
    !!problem,
  );
}

export function rankingsRefreshToast(
  result: RankingRefresh,
  territories: string[] = [],
): ResultToast {
  const scope =
    territories.length > 0 ? ` across ${territories.join(", ")}` : "";
  return toast(
    "Rankings refreshed",
    [
      `Recorded ${result.recorded} ranking(s)${scope}.`,
      result.failed > 0 &&
        `${result.failed} App Store search(es) failed, so those ranks were not updated.`,
      result.remaining > 0 &&
        `${result.remaining} search(es) are left. Refresh again to continue with them.`,
    ],
    result.failed > 0,
  );
}

export function availabilityUpdateToast(
  result: AppAvailabilityResponse,
): ResultToast {
  const disabled = result.territories.filter((t) => t.listed && !t.available).length;
  const failed = result.failed_territories;
  return toast(
    "Availability updated",
    [
      `Snapshot saved · ${disabled} territories disabled.`,
      failed.length > 0 &&
        `${failed.length} failed: ${listErrors(
          failed.map((f) => `${f.territory_name}: ${f.reason}`),
        )}`,
    ],
    failed.length > 0,
  );
}
