import { StrictMode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";

import "./styles.css";
import { createPagesRouter } from "./pages-router";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
const router = createPagesRouter(queryClient);
const root = document.getElementById("root");

if (root) {
  const app = (
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>
  );

  if (root.hasChildNodes()) {
    void router.load().then(() => hydrateRoot(root, app));
  } else {
    createRoot(root).render(app);
  }
}
