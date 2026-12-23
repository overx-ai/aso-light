import type { Localization, LocalizationCreate } from "@/types";

export interface EditableRow extends LocalizationCreate {
  isNew: boolean;
}

/** By locale; `null` is a row the user removed. */
export type LocalizationEdits = Record<
  string,
  { name: string; description: string } | null
>;

export function mergeRows(
  server: Localization[],
  edits: LocalizationEdits,
): EditableRow[] {
  const saved = new Set(server.map((l) => l.locale));
  const added = Object.keys(edits).filter((locale) => !saved.has(locale));
  return [
    ...server.map(({ locale, name, description }) => ({
      locale,
      text: edits[locale] === undefined ? { name, description } : edits[locale],
    })),
    ...added.map((locale) => ({ locale, text: edits[locale] })),
  ].flatMap(({ locale, text }) =>
    text ? [{ locale, ...text, isNew: !saved.has(locale) }] : [],
  );
}
