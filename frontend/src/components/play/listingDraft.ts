import type {
  PlayFieldKind,
  PlayListing,
  PlayListingChange,
  PlayListingFields,
} from "@/types";

export type PlayTextField = Exclude<keyof PlayListingFields, "video">;

export const PLAY_TEXT_FIELDS: {
  key: PlayTextField;
  label: string;
  limit: number;
  kind: PlayFieldKind;
}[] = [
  { key: "title", label: "Title", limit: 30, kind: "play_title" },
  {
    key: "short_description",
    label: "Short description",
    limit: 80,
    kind: "play_short_description",
  },
  {
    key: "full_description",
    label: "Full description",
    limit: 4000,
    kind: "play_full_description",
  },
];

export const EMPTY_LISTING: PlayListingFields = {
  title: "",
  short_description: "",
  full_description: "",
  video: "",
};

export type ListingMap = Record<string, PlayListingFields>;

export function toListingMap(listings: PlayListing[]): ListingMap {
  return Object.fromEntries(
    listings.map((l) => [
      l.language,
      {
        title: l.title ?? "",
        short_description: l.short_description ?? "",
        full_description: l.full_description ?? "",
        video: l.video ?? "",
      },
    ]),
  );
}

function sameFields(a: PlayListingFields, b: PlayListingFields): boolean {
  return (Object.keys(EMPTY_LISTING) as (keyof PlayListingFields)[]).every(
    (k) => a[k] === b[k],
  );
}

export function buildListingChanges(
  loaded: ListingMap,
  edits: ListingMap,
): PlayListingChange[] {
  return Object.entries(edits)
    .filter(([language, after]) => {
      const before = loaded[language];
      return !before || !sameFields(before, after);
    })
    .map(([language, after]) => ({
      language,
      before: loaded[language] ?? null,
      after,
    }));
}

export function exceedsLimits(fields: PlayListingFields): boolean {
  return PLAY_TEXT_FIELDS.some((f) => fields[f.key].length > f.limit);
}

export function currentFields(
  edits: ListingMap,
  loaded: ListingMap,
  language: string,
): PlayListingFields {
  return edits[language] ?? loaded[language] ?? EMPTY_LISTING;
}

export interface ListingTranslation {
  language: string;
  field: PlayTextField;
  /** The text on screen when the translation was requested. */
  replaces: string;
  text: string;
}

/** Drops the translation when its field was edited or its new locale removed meanwhile. */
export function applyTranslation(
  edits: ListingMap,
  loaded: ListingMap,
  { language, field, replaces, text }: ListingTranslation,
): ListingMap {
  const fields = edits[language] ?? loaded[language];
  if (fields?.[field] !== replaces) return edits;
  return { ...edits, [language]: { ...fields, [field]: text } };
}
