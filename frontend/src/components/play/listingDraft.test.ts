import { describe, expect, it } from "vitest";

import { buildListingChanges, EMPTY_LISTING } from "./listingDraft";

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
