import { describe, expect, it } from "vitest";

import { mergeRows, removedRows, sendableEdits } from "@/components/pricing/localizationRows";

const row = (locale: string, name: string) => ({
  id: locale,
  locale,
  name,
  description: "d",
});

describe("mergeRows", () => {
  it("keeps unsaved edits across a refetch and follows the server elsewhere", () => {
    const edits = {
      "de-DE": { name: "Neu", description: "d" },
      it: { name: "Nuovo", description: "" },
      ja: null,
    };

    const rows = mergeRows(
      [row("en-US", "Changed elsewhere"), row("de-DE", "Alt"), row("ja", "J")],
      edits,
    );

    expect(rows.map(({ locale, name, isNew }) => [locale, name, isNew])).toEqual([
      ["en-US", "Changed elsewhere", false],
      ["de-DE", "Neu", false],
      ["it", "Nuovo", true],
    ]);
  });

  it("shows a new locale as saved once the server has it", () => {
    const edits = { it: { name: "Nuovo", description: "d" } };
    expect(mergeRows([row("it", "Nuovo")], edits)).toEqual([
      { locale: "it", name: "Nuovo", description: "d", isNew: false },
    ]);
  });
});

describe("removedRows", () => {
  it("lists only removed languages that Apple has", () => {
    const edits = { "en-US": { name: "New", description: "d" }, ja: null, it: null };
    expect(removedRows([row("en-US", "E"), row("ja", "J")], edits)).toEqual([row("ja", "J")]);
  });
});

describe("sendableEdits", () => {
  it("leaves out a row without a name or description", () => {
    const de = { name: "Neu", description: "d" };
    const edits = { de, it: { name: "Nuovo", description: " " }, ja: null };
    expect(sendableEdits(edits)).toEqual({ de, ja: null });
  });
});
