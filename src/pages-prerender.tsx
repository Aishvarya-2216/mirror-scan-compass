import { Suspense } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { renderToReadableStream } from "react-dom/server";
import { createPagesRouter } from "./pages-router";

export async function renderLandingPage() {
  const queryClient = new QueryClient();
  const router = createPagesRouter(queryClient, true);
  await router.load();
  // The streamed renderer waits for the lazy story boundaries so the saved
  // HTML contains every chapter instead of its empty fallback.
  const stream = await renderToReadableStream(
    <QueryClientProvider client={queryClient}>
      {/* Match the boundary that RouterProvider adds around the client routes. */}
      <Suspense>
        <RouterProvider router={router} />
      </Suspense>
    </QueryClientProvider>,
  );
  await stream.allReady;
  return new Response(stream).text();
}
