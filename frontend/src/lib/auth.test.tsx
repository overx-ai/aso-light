import { describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AuthProvider, useAuth } from "@/lib/auth";

vi.stubGlobal("localStorage", {
  getItem: () => null,
  setItem: () => undefined,
  removeItem: () => undefined,
});

describe("logout", () => {
  it("drops the previous user's query cache", () => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["apps"], [{ id: 1, name: "User A app" }]);

    let auth: ReturnType<typeof useAuth> | undefined;
    function Capture() {
      auth = useAuth();
      return null;
    }
    renderToString(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <Capture />
        </AuthProvider>
      </QueryClientProvider>,
    );

    auth!.logout();

    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });
});
