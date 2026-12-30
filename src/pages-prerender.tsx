import { Suspense } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { renderToString } from "react-dom/server";
import { createPagesRouter } from "./pages-router";

export async function renderLandingPage() {
  const queryClient = new QueryClient();
  const router = createPagesRouter(queryClient, true);
  await router.load();
  return renderToString(
    <QueryClientProvider client={queryClient}>
      {/* Match the boundary that RouterProvider adds around the client routes. */}
      <Suspense>
        <RouterProvider router={router} />
      </Suspense>
    </QueryClientProvider>,
  );
}
