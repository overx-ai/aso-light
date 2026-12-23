import { notifications } from "@mantine/notifications";
import { afterEach, describe, expect, it, vi } from "vitest";

import { errorToast, parseBlobError } from "@/lib/hooks";

const sources = Object.entries(
  import.meta.glob<string>("./*hooks.ts", { query: "?raw", import: "default", eager: true }),
);
const count = (text: string, pattern: RegExp) => text.match(pattern)?.length ?? 0;
const refused = (data: unknown) => ({ response: { data } });

afterEach(() => vi.restoreAllMocks());

describe("errorToast", () => {
  it("shows the reason the backend gives, else the fallback", () => {
    const show = vi.spyOn(notifications, "show").mockReturnValue("id");

    errorToast("Preview failed", "Try again.")(refused({ detail: "No ppp index data" }));
    errorToast("Preview failed", "Try again.")(new Error("Network Error"));

    expect(show.mock.calls.map(([toast]) => toast.message)).toEqual(["No ppp index data", "Try again."]);
  });

  it("finds the reason in the answer to a file download", async () => {
    const error = refused(new Blob([JSON.stringify({ detail: "Localize first" })]));

    await expect(parseBlobError(error)).rejects.toMatchObject(refused({ detail: "Localize first" }));
    const page = refused(new Blob(["<html>"]));
    await expect(parseBlobError(page)).rejects.toBe(page);
  });
});

describe.each(sources)("%s", (_file, source) => {
  it("has no mutation that fails without a reason", () => {
    // The price hooks for a typed price report through useManualPrices.
    const silentOnPurpose = ["useResolvePrice", "useResolveIAPPrice"];
    const silent = source
      .split(/^(?:export )?function /m)
      .filter((body) => count(body, /\buseMutation[<(]/g) > count(body, /\bonError:/g))
      .map((body) => body.slice(0, body.search(/[<(]/)));

    expect(silent.filter((name) => !silentOnPurpose.includes(name))).toEqual([]);
    expect(source).not.toMatch(/onError: \(\) =>/);
  });
});
