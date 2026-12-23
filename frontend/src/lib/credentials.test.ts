import { afterEach, describe, expect, it, vi } from "vitest";

import api from "@/lib/api";
import { deleteCredential } from "@/lib/hooks";

const realAdapter = api.defaults.adapter;

afterEach(() => {
  api.defaults.adapter = realAdapter;
  vi.unstubAllGlobals();
});

describe("deleteCredential", () => {
  it.each([0, 3])("confirms the %i apps the user was shown", async (count) => {
    vi.stubGlobal("localStorage", { getItem: () => null });
    const sent: unknown[] = [];
    api.defaults.adapter = async (config) => {
      sent.push([config.url, config.params]);
      return { data: {}, status: 200, statusText: "", headers: {}, config };
    };

    await deleteCredential({ id: 7, apps_count: count });

    expect(sent).toEqual([["/credentials/7", { confirm_app_count: count }]]);
  });
});
