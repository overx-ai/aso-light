export interface ServerField {
  /** The app, locale and App Store resource that the value belongs to. */
  scope: string;
  server: string;
}

export interface FieldDraft extends ServerField {
  draft: string;
}

export type DraftMap = Record<string, FieldDraft>;

/**
 * `submitted` holds the text a finished save sent. It replaces the last known
 * server value, because the server may store something else than it was sent.
 */
export function reconcileDrafts(
  prev: DraftMap,
  next: Record<string, ServerField>,
  submitted: Record<string, string> = {},
): DraftMap {
  const merged = { ...prev };
  for (const [key, field] of Object.entries(next)) {
    const old = prev[key];
    const dirty =
      old?.scope === field.scope &&
      old.draft !== (submitted[key] ?? old.server);
    merged[key] = { ...field, draft: dirty ? old.draft : field.server };
  }
  return merged;
}
