import { LOCALE_OPTIONS } from "@/components/metadata/localeLabel";
import api, { apiErrorMessage } from "@/lib/api";
import type {
  BulkLocalizationResponse,
  Localization,
  LocalizationCreate,
} from "@/types";

export interface ProductTextsSave {
  /** The texts Apple has, as last loaded. */
  saved: Localization[];
  items: LocalizationCreate[];
  removed: Localization[];
}

export interface ProductTextsResult extends BulkLocalizationResponse {
  deleted: number;
  /** One reason per removed language that Apple may still have. */
  notDeleted: string[];
}

const APPLE_LOCALES = new Set(LOCALE_OPTIONS.map(({ value }) => value));

const languageOf = (locale: string) => locale.split("-")[0];

/** The backend also maps other spellings ("en_US", "nb"), so a code Apple does not list may be any language. */
const mayShareText = (first: string, second: string) =>
  !APPLE_LOCALES.has(first) ||
  !APPLE_LOCALES.has(second) ||
  languageOf(first) === languageOf(second);

/** Deletes come last: when the texts cannot be saved, nothing is lost. */
export async function saveProductTexts(
  path: string,
  { saved, items, removed }: ProductTextsSave,
): Promise<ProductTextsResult> {
  let texts: BulkLocalizationResponse = {
    created: 0,
    updated: 0,
    localizations: saved,
    failed: 0,
    errors: [],
  };
  if (items.length > 0) {
    const response = await api.post<BulkLocalizationResponse>(`${path}/bulk`, {
      localizations: items,
    });
    texts = response.data;
  }

  // The backend saves "th" into an existing "th-TH", which must not be deleted afterwards.
  const savedLocales = new Set(texts.localizations.map(({ locale }) => locale));
  const withoutOwnText = items.filter(({ locale }) => !savedLocales.has(locale));

  const deletedIds = new Set<string>();
  const notDeleted: string[] = [];
  for (const { id, locale } of removed) {
    const sibling = withoutOwnText.find((item) =>
      mayShareText(item.locale, locale),
    );
    if (sibling) {
      notDeleted.push(`${locale}: ${sibling.locale} was not saved as a text of its own`);
      continue;
    }
    try {
      await api.delete(`${path}/${id}`);
      deletedIds.add(id);
    } catch (error) {
      notDeleted.push(`${locale}: ${apiErrorMessage(error, "no answer")}`);
    }
  }
  return {
    ...texts,
    localizations: texts.localizations.filter(({ id }) => !deletedIds.has(id)),
    deleted: deletedIds.size,
    notDeleted,
  };
}
