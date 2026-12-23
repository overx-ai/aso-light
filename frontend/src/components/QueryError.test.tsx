import { MantineProvider } from "@mantine/core";
import { isValidElement, type ReactNode } from "react";
import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import QueryError from "@/components/QueryError";

const refetch = vi.fn();
const failed = {
  isError: true,
  isLoadingError: true,
  isFetching: false,
  error: { response: { data: { detail: "Apple rejected the key" } } } as unknown as Error,
  refetch,
};

const html = (node: ReactNode) => renderToString(<MantineProvider>{node}</MantineProvider>);

function clickHandlers(node: ReactNode): (() => void)[] {
  if (Array.isArray(node)) return node.flatMap(clickHandlers);
  if (!isValidElement<{ onClick?: () => void; children?: ReactNode }>(node)) return [];
  const { onClick, children } = node.props;
  return [...(onClick ? [onClick] : []), ...clickHandlers(children)];
}

describe("QueryError", () => {
  it("shows the backend's reason and tries again on click", () => {
    const text = html(<QueryError query={failed} what="your apps" />);
    expect(text).toContain("Could not load your apps");
    expect(text).toContain("Apple rejected the key");

    const [tryAgain] = clickHandlers(QueryError({ query: failed, what: "your apps" }));
    tryAgain();
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("says that loaded data may be out of date when only a refresh failed", () => {
    const text = html(<QueryError query={{ ...failed, isLoadingError: false }} what="your apps" />);
    expect(text).toContain("Could not refresh your apps");
    expect(text).toContain("may be out of date");
  });

  it("shows nothing for a query that is fine", () => {
    expect(QueryError({ query: { ...failed, isError: false }, what: "your apps" })).toBeNull();
  });
});
