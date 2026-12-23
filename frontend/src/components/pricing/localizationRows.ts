import type { Localization, LocalizationCreate } from "@/types";

export interface EditableRow extends LocalizationCreate {
  isNew: boolean;
}

export type LocalizationText = Pick<LocalizationCreate, "name" | "description">;

/** By locale; `null` is a row the user removed. */
export type LocalizationEdits = Record<string, LocalizationText | null>;

const isFilled = (value: unknown) =>
  typeof value === "string" && value.trim() !== "";

export function isComplete({ name, description }: LocalizationText): boolean {
  return isFilled(name) && isFilled(description);
}

/** A row without a name or description is not sent, so its text stays unsaved. */
export function sendableEdits(edits: LocalizationEdits): LocalizationEdits {
  return Object.fromEntries(
    Object.entries(edits).filter(
      ([, text]) => text === null || isComplete(text),
    ),
  );
}

export function removedRows(
  server: Localization[],
  edits: LocalizationEdits,
): Localization[] {
  return server.filter(({ locale }) => edits[locale] === null);
}

export function mergeRows(
  server: Localization[],
  edits: LocalizationEdits,
): EditableRow[] {
  const saved = new Set(server.map((l) => l.locale));
  const texts: LocalizationEdits = {
    ...Object.fromEntries(
      server.map(({ locale, name, description }) => [
        locale,
        { name, description },
      ]),
    ),
    ...edits,
  };
  return Object.entries(texts).flatMap(([locale, text]) =>
    text ? [{ locale, ...text, isNew: !saved.has(locale) }] : [],
  );
}
