import { copyFileSync, existsSync, mkdirSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import tsconfigPaths from "vite-tsconfig-paths";
import { publicPagePaths } from "./src/lib/public-page-paths";

export default defineConfig({
  base: "/mirror-scan-compass/",
  publicDir: "public",
  resolve: {
    alias: {
      "@/lib/mirror-api": resolve(__dirname, "src/lib/pages-api-stub.ts"),
    },
  },
  plugins: [
    {
      name: "stub-mirror-api-for-pages",
      enforce: "pre",
      resolveId(source) {
        if (source === "@/lib/mirror-api" || source.endsWith("/mirror-api")) {
          return resolve(__dirname, "src/lib/pages-api-stub.ts");
        }
        return null;
      },
    },
    tsconfigPaths(),
    tailwindcss(),
    react(),
    {
      name: "pages-index-fallback",
      closeBundle() {
        const outDir = resolve(__dirname, "dist-pages");
        const pagesHtml = resolve(outDir, "pages.html");
        const indexHtml = resolve(outDir, "index.html");
        const notFoundHtml = resolve(outDir, "404.html");
        if (existsSync(pagesHtml)) {
          copyFileSync(pagesHtml, indexHtml);
          copyFileSync(pagesHtml, notFoundHtml);
          for (const path of Object.values(publicPagePaths)) {
            const directory = resolve(outDir, path.slice(1));
            mkdirSync(directory, { recursive: true });
            copyFileSync(pagesHtml, resolve(directory, "index.html"));
          }
          rmSync(pagesHtml);
        }
      },
    },
  ],
  build: {
    outDir: "dist-pages",
    emptyOutDir: true,
    rollupOptions: {
      input: resolve(__dirname, "pages.html"),
    },
  },
});
