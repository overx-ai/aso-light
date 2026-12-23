import { describe, expect, it } from "vitest";

import { mergeRows, sendableEdits } from "@/components/pricing/localizationRows";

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

describe("sendableEdits", () => {
  it("leaves out a row without a name or description", () => {
    const de = { name: "Neu", description: "d" };
    const edits = { de, it: { name: "Nuovo", description: " " }, ja: null };
    expect(sendableEdits(edits)).toEqual({ de, ja: null });
  });
});
