import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { createServer, defineConfig } from "vite";
import tsconfigPaths from "vite-tsconfig-paths";
import { publicPagePaths } from "./src/lib/public-page-paths";

const base = "/mirror-scan-compass/";

export default defineConfig({
  base,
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
      apply: "build",
      async closeBundle() {
        const outDir = resolve(__dirname, "dist-pages");
        const pagesHtml = resolve(outDir, "pages.html");
        const indexHtml = resolve(outDir, "index.html");
        const notFoundHtml = resolve(outDir, "404.html");
        if (existsSync(pagesHtml)) {
          const shell = readFileSync(pagesHtml, "utf8");
          const renderer = await createServer({
            configFile: resolve(__dirname, "vite.pages.config.ts"),
            server: { middlewareMode: true, ws: false },
            appType: "custom",
            optimizeDeps: { noDiscovery: true, include: [] },
          });
          try {
            const { renderLandingPage } = await renderer.ssrLoadModule("/src/pages-prerender.tsx");
            const markup = await renderLandingPage();
            if (!markup) throw new Error("Pages landing prerender produced no markup");
            // The prerendered landing can paint from the document response.
            // Secondary routes still use the cacheable external stylesheet.
            const landingShell = shell
              .replace(/<link rel="stylesheet"[^>]*href="([^"]+)"[^>]*>/g, (_, href: string) => {
                // Keep the shared stylesheet external and cacheable; the
                // preload starts its fetch at high priority as soon as the
                // document head is parsed.
                return `<link rel="preload" as="style" href="${href}" fetchpriority="high" /><link rel="stylesheet" href="${href}" />`;
              })
              .replace(/<link rel="modulepreload"[^>]*>/g, "")
              .replace(
                /<script type="module"[^>]*src="([^"]+)"[^>]*><\/script>/,
                (_, src: string) => {
                  // Paint the HTML before requesting the interactive code.
                  // Wait for the load event, then idle time, so hydration does
                  // not compete with the first paint's style and layout work.
                  return `<script type="module">addEventListener("load", () => (window.requestIdleCallback || ((cb) => setTimeout(cb, 200)))(() => import(${JSON.stringify(src)}), { timeout: 2500 }));</script>`;
                },
              );
            writeFileSync(
              indexHtml,
              landingShell.replace(
                '<div id="root"></div>',
                () => '<div id="root">' + markup + "</div>",
              ),
            );
          } finally {
            await renderer.close();
          }

          const routeShell = shell.replace(/<link\s+[^>]*?as="image"[^>]*?>/g, "");
          writeFileSync(notFoundHtml, routeShell);
          for (const path of Object.values(publicPagePaths)) {
            const directory = resolve(outDir, path.slice(1));
            mkdirSync(directory, { recursive: true });
            writeFileSync(resolve(directory, "index.html"), routeShell);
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
