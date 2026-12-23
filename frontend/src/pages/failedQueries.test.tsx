import { MantineProvider } from "@mantine/core";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ComponentType } from "react";
import { renderToString } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

const REASON = "The database is being repaired";
const EMPTY_STATE = /\b(No (records|anomalies|[a-z -]+ (yet|found|visible|here|configured|available))|not connected|Nothing to)\b[^<]*/gi;

/** Every query of the page has already failed, as after a stopped backend. */
class FailedQueries extends QueryCache {
  build: QueryCache["build"] = (client, options, state) =>
    super.build(client, options, {
      data: undefined,
      dataUpdateCount: 0,
      dataUpdatedAt: 0,
      error: { response: { data: { detail: REASON } } } as never,
      errorUpdateCount: 1,
      errorUpdatedAt: 1,
      fetchFailureCount: 1,
      fetchFailureReason: null,
      fetchMeta: null,
      isInvalidated: false,
      fetchStatus: "idle",
      ...state,
      status: "error",
    });
}

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {} });

const pages = import.meta.glob<{ default: ComponentType }>("./*.tsx");

function render(Page: ComponentType): string {
  const client = new QueryClient({
    queryCache: new FailedQueries(),
    defaultOptions: { queries: { retryOnMount: false } },
  });
  return renderToString(
    <MantineProvider>
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/apps/1/x"]}>
          <Routes>
            <Route path="/apps/:id/x" element={<Page />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    </MantineProvider>,
  );
}

const WITHOUT_QUERIES = ["LoginPage", "RegisterPage"];
const LOADS_ON_ITS_SECOND_TAB = "Compare";
const names = Object.keys(pages)
  .map((path) => path.slice(2, -".tsx".length))
  .filter((name) => !name.includes(".test") && !WITHOUT_QUERIES.includes(name));

describe("a page whose queries failed", () => {
  it.each(names)("%s says so instead of looking empty", async (name) => {
    const html = render((await pages[`./${name}.tsx`]()).default);

    expect(html.match(EMPTY_STATE) ?? []).toEqual([]);
    if (name !== LOADS_ON_ITS_SECOND_TAB) expect(html).toContain(REASON);
  });
});
