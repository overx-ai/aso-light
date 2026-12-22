// Display names for Apple's 50 App Store locales. A backend test fails when this
// set differs from cross_localization.py.

const LOCALE_LABELS: Record<string, string> = {
  "en-US": "English (US)",
  "en-GB": "English (UK)",
  "en-AU": "English (Australia)",
  "en-CA": "English (Canada)",
  "de-DE": "German (Germany)",
  "fr-FR": "French (France)",
  "fr-CA": "French (Canada)",
  "es-MX": "Spanish (Mexico)",
  "es-ES": "Spanish (Spain)",
  "ja": "Japanese",
  "ko": "Korean",
  "zh-Hans": "Chinese (Simplified)",
  "zh-Hant": "Chinese (Traditional)",
  "pt-BR": "Portuguese (Brazil)",
  "pt-PT": "Portuguese (Portugal)",
  "it": "Italian",
  "nl-NL": "Dutch",
  "sv": "Swedish",
  "pl": "Polish",
  "no": "Norwegian",
  "da": "Danish",
  "fi": "Finnish",
  "el": "Greek",
  "ru": "Russian",
  "hi": "Hindi",
  "tr": "Turkish",
  "ar-SA": "Arabic",
  "he": "Hebrew",
  "ms": "Malay",
  "vi": "Vietnamese",
  "id": "Indonesian",
  "th": "Thai",
  "uk": "Ukrainian",
  "cs": "Czech",
  "ro": "Romanian",
  "hu": "Hungarian",
  "ca": "Catalan",
  "hr": "Croatian",
  "sk": "Slovak",
  "sl-SI": "Slovenian",
  "bn-BD": "Bengali",
  "gu-IN": "Gujarati",
  "kn-IN": "Kannada",
  "ml-IN": "Malayalam",
  "mr-IN": "Marathi",
  "or-IN": "Odia",
  "pa-IN": "Punjabi",
  "ta-IN": "Tamil",
  "te-IN": "Telugu",
  "ur-PK": "Urdu",
};

export const LOCALE_OPTIONS = Object.keys(LOCALE_LABELS).map((value) => ({
  value,
  label: localeWithCode(value),
}));

let displayNames: Intl.DisplayNames | null = null;
function getDisplayNames(): Intl.DisplayNames | null {
  if (displayNames) return displayNames;
  if (typeof Intl !== "undefined" && "DisplayNames" in Intl) {
    try {
      displayNames = new Intl.DisplayNames(["en"], { type: "language" });
      return displayNames;
    } catch {
      return null;
    }
  }
  return null;
}

/**
 * Best-effort human label for an Apple locale code.
 * Falls back to Intl.DisplayNames, then to the raw code.
 */
export function localeLabel(locale: string): string {
  if (LOCALE_LABELS[locale]) return LOCALE_LABELS[locale];
  const dn = getDisplayNames();
  if (dn) {
    try {
      const out = dn.of(locale);
      if (out && out !== locale) return out;
    } catch {
      // fall through
    }
  }
  return locale;
}

export function localeWithCode(locale: string): string {
  const label = localeLabel(locale);
  return label === locale ? locale : `${label} (${locale})`;
}
