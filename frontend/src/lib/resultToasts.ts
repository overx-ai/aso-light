import type {
  AppAvailabilityResponse,
  BulkLocalizationResponse,
  PriceApplyResponse,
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
      introFailed &&
        `Free trial: ${
          result.intro_offer_error ||
          `${result.intro_offer_failed ?? 0} territories failed.`
        }`,
      !introFailed && !!result.intro_offer_synced && "Free trial applied.",
    ],
    result.failed > 0 || result.skipped > 0 || introFailed,
  );
}

export function availabilityUpdateToast(
  result: AppAvailabilityResponse,
): ResultToast {
  const disabled = result.territories.filter((t) => !t.available).length;
  const failed = result.failed_territories;
  return toast(
    "Availability updated",
    [
      `Snapshot saved · ${disabled} territories disabled.`,
      failed.length > 0 &&
        `${failed.length} not changed: ${listErrors(
          failed.map((f) => `${f.territory_name}: ${f.reason}`),
        )}`,
    ],
    failed.length > 0,
  );
}
