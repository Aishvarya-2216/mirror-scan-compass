import { build } from "esbuild";

const entries = ["react", "vue", "preact", "lit", "alpine"];
await build({
  entryPoints: Object.fromEntries(entries.map((name) => [name, `./${name}.mjs`])),
  outdir: "dist",
  bundle: true,
  minify: true,
  format: "esm",
  target: "es2022",
  legalComments: "inline",
  define: { "process.env.NODE_ENV": '"production"' },
});
