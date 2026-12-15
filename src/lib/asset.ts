/**
 * Base-path-aware URL for a file served from `public/`.
 *
 * Vite rewrites asset URLs it processes itself (CSS `url()`, HTML tags,
 * imported assets), but plain string literals in components — an `<img src>`,
 * an SVG `href`, a texture path — are emitted verbatim. Referencing those as
 * root-absolute (`/mirror.svg`) breaks when the app is served from a subpath:
 * on GitHub Pages the site lives under `/mirror-scan-compass/`, so
 * `/mirror.svg` resolves outside the project and 404s.
 *
 * `import.meta.env.BASE_URL` is the configured Vite base — `/` for the Azure
 * SSR deployment, `/mirror-scan-compass/` for the GitHub Pages build — so
 * prefixing with it resolves correctly in both, and stays identical to the
 * previous root-absolute path when the base is `/`.
 */
export function assetUrl(path: string): string {
  const base = import.meta.env.BASE_URL ?? "/";
  return `${base}${path.replace(/^\/+/, "")}`;
}
