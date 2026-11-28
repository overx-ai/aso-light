import { afterEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";

import api from "@/lib/api";
import { compareImageQueryOptions } from "@/lib/cpp-hooks";

const realAdapter = api.defaults.adapter;

afterEach(() => {
  api.defaults.adapter = realAdapter;
  vi.unstubAllGlobals();
});

describe("compareImageQueryOptions", () => {
  // The cache outlives the component. An object URL in the cache is revoked by
  // the first consumer's unmount and then served "fresh" to the next one.
  it("caches the Blob itself, never a revocable object URL", async () => {
    vi.stubGlobal("localStorage", { getItem: () => null });
    const png = new Blob(["png"], { type: "image/png" });
    api.defaults.adapter = async (config) => ({
      data: png,
      status: 200,
      statusText: "",
      headers: {},
      config,
    });

    const queryClient = new QueryClient();
    const options = compareImageQueryOptions(1, "cpp-a", "en-US", "APP_IPHONE_67");
    await queryClient.fetchQuery(options);

    expect(queryClient.getQueryData(options.queryKey)).toBe(png);
  });
});
