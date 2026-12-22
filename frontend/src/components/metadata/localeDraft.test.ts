import { describe, expect, it } from "vitest";

import { reconcileDrafts, type DraftMap, type ServerField } from "./localeDraft";

const APP_INFO = "1/en-US/info-1";
const VERSION = "1/en-US/version-1";

const field = (scope: string, server: string): ServerField => ({ scope, server });

const SERVER = {
  name: field(APP_INFO, "Notes"),
  description: field(VERSION, "Old description"),
  keywords: field(VERSION, "old,keywords"),
};

function type(drafts: DraftMap, key: string, draft: string): DraftMap {
  return { ...drafts, [key]: { ...drafts[key], draft } };
}

function saved(
  drafts: DraftMap,
  key: string,
  submitted: string,
  stored: string,
): DraftMap {
  const { scope } = drafts[key];
  return reconcileDrafts(
    drafts,
    { [key]: field(scope, stored) },
    { [key]: submitted },
  );
}

function texts(drafts: DraftMap): Record<string, string> {
  return Object.fromEntries(
    Object.entries(drafts).map(([key, f]) => [key, f.draft]),
  );
}

const loaded = reconcileDrafts({}, SERVER);

describe("reconcileDrafts", () => {
  it("keeps the dirty field on a refetch and refreshes the clean ones", () => {
    const drafts = type(loaded, "keywords", "new,keywords");

    const next = reconcileDrafts(drafts, {
      ...SERVER,
      name: field(APP_INFO, "Notes Pro"),
      description: field(VERSION, "New description"),
    });

    expect(texts(next)).toEqual({
      name: "Notes Pro",
      description: "New description",
      keywords: "new,keywords",
    });
  });

  it("keeps the user's text when the server changed the same field", () => {
    const drafts = type(loaded, "keywords", "mine");
    const changed = { ...SERVER, keywords: field(VERSION, "theirs") };

    const once = reconcileDrafts(drafts, changed);
    const twice = reconcileDrafts(once, changed);

    expect(twice.keywords).toEqual({
      scope: VERSION,
      server: "theirs",
      draft: "mine",
    });
  });

  it("resets every field when the locale changes", () => {
    const drafts = type(type(loaded, "name", "Mine"), "keywords", "mine");

    const next = reconcileDrafts(drafts, {
      name: field("1/de-DE/info-1", "Notizen"),
      description: field("1/de-DE/version-1", ""),
      keywords: field("1/de-DE/version-1", "alt"),
    });

    expect(texts(next)).toEqual({
      name: "Notizen",
      description: "",
      keywords: "alt",
    });
  });

  it("resets only the version fields when another version is edited", () => {
    const drafts = type(type(loaded, "name", "Mine"), "keywords", "mine");

    const next = reconcileDrafts(drafts, {
      ...SERVER,
      description: field("1/en-US/version-2", "Old description"),
      keywords: field("1/en-US/version-2", "old,keywords"),
    });

    expect(texts(next)).toEqual({
      name: "Mine",
      description: "Old description",
      keywords: "old,keywords",
    });
  });

  it("makes a saved field clean, normalised or not, so it follows the server", () => {
    const drafts = type(loaded, "keywords", "a, b ");

    const settled = saved(drafts, "keywords", "a, b ", "a,b");
    expect(settled.keywords).toEqual({
      scope: VERSION,
      server: "a,b",
      draft: "a,b",
    });

    const next = reconcileDrafts(settled, {
      ...SERVER,
      keywords: field(VERSION, "a,b,c"),
    });
    expect(next.keywords.draft).toBe("a,b,c");
  });

  it.each(["even newer", "old,keywords"])(
    "keeps text typed while the field was being saved: %s",
    (typedLater) => {
      const drafts = type(loaded, "keywords", typedLater);

      const settled = saved(drafts, "keywords", "new", "new");
      const next = reconcileDrafts(settled, {
        ...SERVER,
        keywords: field(VERSION, "new"),
      });

      expect(next.keywords).toEqual({
        scope: VERSION,
        server: "new",
        draft: typedLater,
      });
    },
  );

  it("keeps text for a missing localization when the first save creates it", () => {
    const missing = reconcileDrafts(
      {},
      {
        ...SERVER,
        description: field(VERSION, ""),
        keywords: field(VERSION, ""),
      },
    );
    const drafts = type(type(missing, "description", "Text"), "keywords", "mine");

    const next = reconcileDrafts(
      saved(drafts, "description", "Text", "Text"),
      { ...SERVER, description: field(VERSION, "Text"), keywords: field(VERSION, "") },
    );

    expect(texts(next)).toEqual({
      name: "Notes",
      description: "Text",
      keywords: "mine",
    });
  });
});
