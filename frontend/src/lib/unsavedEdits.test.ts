import { describe, expect, it } from "vitest";

import { disabledCodes, dropSaved } from "@/lib/unsavedEdits";

describe("dropSaved", () => {
  it("keeps what was changed or added after the save was sent", () => {
    const sent = { name: "A", project: "P", app: null };
    const now = { name: "A", project: "P2", app: null, key: "K" };
    expect(dropSaved(now, sent)).toEqual({ project: "P2", key: "K" });
  });

  it("compares edited rows by identity", () => {
    const row = { name: "A" };
    expect(dropSaved({ de: row, fr: { name: "B" } }, { de: row, fr: { name: "B" } })).toEqual({
      fr: { name: "B" },
    });
  });
});

describe("disabledCodes", () => {
  const server = (off: string[]) =>
    ["US", "DE", "FR"].map((territory_code) => ({
      territory_code,
      available: !off.includes(territory_code),
    }));

  it("keeps a switch across a refetch and follows the server elsewhere", () => {
    const edits = { US: false };
    expect([...disabledCodes(server([]), edits)]).toEqual(["US"]);
    expect([...disabledCodes(server(["FR"]), edits)]).toEqual(["US", "FR"]);
  });

  it("lets an edit switch a territory back on", () => {
    expect([...disabledCodes(server(["US", "FR"]), { US: true })]).toEqual(["FR"]);
  });
});
