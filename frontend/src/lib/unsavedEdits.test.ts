import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import {
  chosenLocales,
  disabledCodes,
  dropSaved,
  storeSaved,
  unsavedSwitches,
} from "@/lib/unsavedEdits";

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

describe("unsavedSwitches", () => {
  it("keeps refused and newer switches after a save", () => {
    const saved = [
      { territory_code: "US", available: false },
      { territory_code: "DE", available: true },
      { territory_code: "FR", available: false },
    ];
    // US was saved, DE was refused, FR was switched back on during the save.
    expect(unsavedSwitches(saved, { US: false, DE: false, FR: true })).toEqual({
      DE: false,
      FR: true,
    });
  });
});

describe("storeSaved", () => {
  it("is not replaced by a refetch that started before the save", async () => {
    const queryClient = new QueryClient();
    const queryKey = ["form"];
    queryClient.setQueryData(queryKey, { name: "old" });
    let answer = (_: { name: string }) => {};
    const refetch = queryClient
      .fetchQuery({
        queryKey,
        queryFn: () =>
          new Promise<{ name: string }>((resolve) => {
            answer = resolve;
          }),
      })
      .catch(() => undefined);

    await storeSaved(queryClient, queryKey, { name: "saved" });
    answer({ name: "old" });
    await refetch;

    expect(queryClient.getQueryData(queryKey)).toEqual({ name: "saved" });
  });
});

describe("chosenLocales", () => {
  it("offers the first missing locales until the user chooses", () => {
    expect(chosenLocales(["de-DE", "fr-FR", "it"], null, 2)).toEqual(["de-DE", "fr-FR"]);
  });

  it("keeps the choice when the list of missing locales changes", () => {
    expect(chosenLocales(["de-DE", "es-ES", "fr-FR"], ["fr-FR"], 30)).toEqual(["fr-FR"]);
    expect(chosenLocales(["de-DE", "fr-FR"], [], 30)).toEqual([]);
  });

  it("drops a chosen locale that is no longer missing", () => {
    expect(chosenLocales(["fr-FR"], ["de-DE", "fr-FR"], 30)).toEqual(["fr-FR"]);
  });
});
