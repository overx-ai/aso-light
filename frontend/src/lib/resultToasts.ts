import type { ProductTextsResult } from "@/lib/productTexts";
import type {
  AppAvailabilityResponse,
  AppSyncResponse,
  PriceApplyResponse,
  PricePointSyncResponse,
  RankingRefresh,
} from "@/types";

const MAX_LISTED_ERRORS = 3;

export type ResultToast = {
  title: string;
  message: string;
  color: "green" | "yellow" | "red";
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
  result: ProductTextsResult,
): ResultToast {
  return toast(
    "Localizations saved",
    [
      `Created ${result.created}, updated ${result.updated}, deleted ${result.deleted} localizations.`,
      result.failed > 0 && `${result.failed} failed: ${listErrors(result.errors)}`,
      result.notDeleted.length > 0 &&
        `${result.notDeleted.length} not deleted: ${listErrors(result.notDeleted)}`,
    ],
    result.failed > 0 || result.notDeleted.length > 0,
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
        `${result.skipped} skipped: ${listErrors(
          result.skipped_items.map((s) => `${s.territory_code}: ${s.reason}`),
        )}.`,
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

export function appSyncToast({ synced, failures }: AppSyncResponse): ResultToast {
  return toast(
    "Apps synced",
    [
      `Synced ${synced} app(s) from App Store Connect.`,
      failures.length > 0 && `Not synced with ${listErrors(failures)}`,
    ],
    failures.length > 0,
  );
}

export function priceTierSyncToast(result: PricePointSyncResponse): ResultToast {
  return toast(
    "Price tiers synced",
    [
      `Prices for ${result.territories_synced} territories are stored.`,
      result.territories_failed > 0 &&
        `${result.territories_failed} failed. Sync again to load the rest.`,
      result.failure ?? false,
    ],
    result.territories_failed > 0,
  );
}

export function asaSyncToast(result: {
  status: string;
  error_log: string[];
}): ResultToast {
  const [first = ""] = result.error_log;
  if (result.status === "done") {
    return { title: "ASA sync complete", message: "Data refreshed.", color: "green" };
  }
  if (result.status === "partial") {
    return {
      title: "ASA sync incomplete",
      message: `${result.error_log.length} part(s) failed; the next sync loads the missing days. First: ${first}`,
      color: "yellow",
    };
  }
  return { title: "ASA sync failed", message: first, color: "red" };
}
