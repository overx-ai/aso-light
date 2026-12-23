import { MantineProvider } from "@mantine/core";
import {
  InfiniteQueryObserver,
  QueryClient,
  QueryClientProvider,
  type QueryState,
} from "@tanstack/react-query";
import { renderToString } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import api from "@/lib/api";
import { reviewsQueryOptions } from "@/lib/hooks";
import ReviewsPage from "@/pages/ReviewsPage";

vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {}, removeItem: () => {} });

const review = (id: string) => ({
  id, rating: 5, title: `Title ${id}`, body: null, territory: "USA", theme: "other",
  reviewer_nickname: null, created_date: null, response: null,
});

describe("reviews", () => {
  it("load page by page until Apple has no more", async () => {
    const pages: Record<string, object> = {
      first: { items: [review("a"), review("b")], next_cursor: "c2" },
      // A review written in between moves "b" to the next page.
      c2: { items: [review("b"), review("c")], next_cursor: null },
    };
    const get = vi.spyOn(api, "get").mockImplementation(async (_url, config) => ({
      data: pages[config?.params.cursor ?? "first"],
    }));
    const observer = new InfiniteQueryObserver(new QueryClient(), reviewsQueryOptions(1, { rating: 5 }));

    await observer.refetch();
    expect(observer.getCurrentResult().hasNextPage).toBe(true);
    await observer.fetchNextPage();

    const { data, hasNextPage } = observer.getCurrentResult();
    expect(data?.map((r) => r.id)).toEqual(["a", "b", "c"]);
    expect(hasNextPage).toBe(false);
    expect(get.mock.calls[1][1]?.params).toMatchObject({ cursor: "c2", rating: 5 });
  });

  function page(items: object[], next_cursor: string | null, state: Partial<QueryState> = {}) {
    const client = new QueryClient();
    const { queryKey } = reviewsQueryOptions(1);
    client.setQueryData<unknown>(queryKey, {
      pages: [{ items, next_cursor }],
      pageParams: [null],
    });
    client.getQueryCache().find({ queryKey })?.setState(state);
    return renderToString(
      <MantineProvider>
        <QueryClientProvider client={client}>
          <MemoryRouter initialEntries={["/apps/1/reviews"]}>
            <Routes>
              <Route path="/apps/:id/reviews" element={<ReviewsPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>
      </MantineProvider>,
    );
  }

  it("offer more only while there is more", () => {
    expect(page([review("a")], "c2")).toContain("Load more");
    expect(page([review("a")], null)).not.toContain("Load more");
  });

  it("offer more only once the loaded ones are up to date", () => {
    const disabled = 'disabled=""';
    expect(page([review("a")], "c2")).not.toContain(disabled);
    expect(page([review("a")], "c2", { fetchStatus: "fetching" })).toContain(disabled);
    expect(page([review("a")], "c2", { status: "error", error: new Error() })).toContain(disabled);
  });

  it("do not claim that nothing matches while older reviews are not loaded", () => {
    expect(page([], "c2")).not.toContain("No reviews match");
    expect(page([], null)).toContain("No reviews match");
  });
});
