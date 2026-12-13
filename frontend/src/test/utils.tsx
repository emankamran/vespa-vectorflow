/** Shared test helpers: provider rendering + API fetch stubbing. */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MantineProvider } from "@mantine/core";
import { render, type RenderOptions } from "@testing-library/react";
import type { ReactNode } from "react";
import { vi } from "vitest";

export function makeTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
}

export function renderWithProviders(
  ui: ReactNode,
  { queryClient = makeTestQueryClient(), ...renderOptions }: RenderOptions & {
    queryClient?: QueryClient;
  } = {},
) {
  return render(
    <MantineProvider>
      <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
    </MantineProvider>,
    renderOptions,
  );
}

/** Route-based fetch stub: matches by URL substring, returns JSON bodies. */
export function stubApiRoutes(
  routes: Array<{ match: string | RegExp; body: unknown }>,
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input.toString();
    for (const route of routes) {
      if (
        (typeof route.match === "string"
          ? url.includes(route.match)
          : route.match.test(url)) &&
        !url.startsWith("http")
      ) {
        return new Response(JSON.stringify(route.body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
    }
    return new Response(
      JSON.stringify({
        error: { code: "not_stubbed", message: `no stub for ${url}` },
      }),
      { status: 404, headers: { "Content-Type": "application/json" } },
    );
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
