import { describe, expect, it } from "vitest";

import {
  applyTranslation,
  buildListingChanges,
  EMPTY_LISTING,
} from "./listingDraft";

const EN = { ...EMPTY_LISTING, title: "Notes" };

describe("buildListingChanges", () => {
  it("sends edited and new locales with their loaded values as before", () => {
    const changes = buildListingChanges(
      { "en-US": EN, "de-DE": { ...EN, title: "Notizen" } },
      {
        "en-US": { ...EN, title: "Notes Pro" },
        "de-DE": { ...EN, title: "Notizen" },
        "fr-FR": EMPTY_LISTING,
      },
    );

    expect(changes).toEqual([
      { language: "en-US", before: EN, after: { ...EN, title: "Notes Pro" } },
      { language: "fr-FR", before: null, after: EMPTY_LISTING },
    ]);
  });
});

describe("applyTranslation", () => {
  const loaded = { "en-US": EN, "de-DE": { ...EN, title: "Alt", video: "v" } };
  const translation = {
    language: "de-DE",
    field: "title" as const,
    replaces: "Alt",
    text: "Notizen",
  };

  it("keeps text typed in other fields and locales meanwhile", () => {
    const edits = {
      "de-DE": { ...loaded["de-DE"], short_description: "getippt" },
      "fr-FR": EMPTY_LISTING,
    };

    expect(applyTranslation(edits, loaded, translation)).toEqual({
      "de-DE": { ...edits["de-DE"], title: "Notizen" },
      "fr-FR": EMPTY_LISTING,
    });
  });

  it("does not replace newer text in the same field", () => {
    const edits = { "de-DE": { ...loaded["de-DE"], title: "Neuer" } };
    expect(applyTranslation(edits, loaded, translation)).toBe(edits);
  });

  it("starts from the loaded listing when the locale has no edits", () => {
    expect(applyTranslation({}, loaded, translation)).toEqual({
      "de-DE": { ...loaded["de-DE"], title: "Notizen" },
    });
  });
});
