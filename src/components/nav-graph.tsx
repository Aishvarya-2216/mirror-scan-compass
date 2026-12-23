/**
 * The navigation graph, drawn from the crawler's real `NavigationGraph`.
 *
 * Implementation choice: plain SVG (for edges) plus absolutely positioned
 * buttons (for nodes). No layout library is pulled in — the repository's
 * dependency set is frozen by `bun.lock`, and a BFS-depth layout is a few lines
 * of arithmetic (`layoutGraph` in `mirror-format.ts`). It also keeps every node
 * a real, focusable `<button>`, which is what makes it usable by keyboard and
 * screen readers.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, GitBranch } from "lucide-react";

import { EmptyState } from "./mirror-bits";
import { layoutGraph, nodeStateDot, nodeStateLabel, pathLabel } from "@/lib/mirror-format";
import type { NavigationGraph } from "@/lib/mirror-contracts";

export interface NavGraphProps {
  graph: NavigationGraph;
  /** Per-node finding counts, keyed by node URL. */
  countsByUrl?: Record<string, number>;
  selectedUrl?: string | null;
  onSelect?: (url: string) => void;
}

function shortPath(url: string): string {
  const path = pathLabel(url);
  if (path === "/" || path === "") return "/";
  const segments = path.split("/").filter(Boolean);
  return `/${segments[segments.length - 1] ?? ""}`;
}

export function NavGraph({ graph, countsByUrl = {}, selectedUrl = null, onSelect }: NavGraphProps) {
  const layout = useMemo(() => layoutGraph(graph), [graph]);
  const panel = useRef<HTMLDivElement>(null);
  const [available, setAvailable] = useState(0);
  const [fit, setFit] = useState(false);
  const hasNodes = graph.nodes.length > 0;
  useEffect(() => {
    const element = panel.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setAvailable(element.clientWidth));
    observer.observe(element);
    return () => observer.disconnect();
  }, [hasNodes]);
  const scale = fit && available > 0 ? Math.min(1, available / layout.width) : 1;

  if (!hasNodes) {
    return (
      <EmptyState
        icon={<GitBranch className="size-5" />}
        title="No pages discovered yet"
        description="The crawler has not reported any pages for this run. Nothing is shown rather than a placeholder graph."
      />
    );
  }

  return (
    <div ref={panel} className="min-w-0 max-w-full">
      {available > 0 && available < 420 ? (
        <ul aria-label="Routes by depth" className="space-y-2">
          {graph.nodes.map((node) => (
            <li key={node.url} className="min-w-0">
              <button
                type="button"
                className="flex min-h-11 w-full min-w-0 flex-col rounded-lg border border-border px-3 py-2 text-left text-xs [overflow-wrap:anywhere]"
                aria-pressed={selectedUrl === node.url}
                title={node.url}
                onClick={() => onSelect?.(node.url)}
              >
                <span className="max-w-full font-mono">{pathLabel(node.url)}</span>
                <span className="text-muted-foreground">
                  Depth {node.depth} · {nodeStateLabel(node.state)}
                  {node.status_code != null && ` · HTTP ${node.status_code}`}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <>
          {available > 0 && available < layout.width && (
            <button
              type="button"
              className="mb-2 min-h-11 rounded-lg border border-border px-3 text-xs"
              onClick={() => {
                setFit(!fit);
                panel.current?.querySelector("[data-graph-scroll]")?.scrollTo(0, 0);
              }}
              aria-pressed={fit}
            >
              Fit graph to view
            </button>
          )}
          <div
            data-graph-scroll
            className="min-w-0 max-w-full overflow-x-auto rounded-lg border border-border/75 bg-background/75"
          >
            <div
              className="relative overflow-hidden"
              style={{ width: layout.width * scale, height: layout.height * scale }}
            >
              <div
                className="absolute left-0 top-0 origin-top-left"
                style={{ width: layout.width, height: layout.height, transform: `scale(${scale})` }}
              >
                <svg
                  className="absolute inset-0"
                  width={layout.width}
                  height={layout.height}
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  fill="none"
                  aria-hidden="true"
                >
                  {layout.edges.map((edge) => (
                    <path
                      key={`${edge.from}->${edge.to}`}
                      d={edge.path}
                      stroke={edge.broken ? "var(--critical)" : "var(--muted-text)"}
                      strokeWidth={edge.broken ? 1.8 : 1.5}
                      strokeDasharray={edge.broken ? "5 5" : "none"}
                      markerEnd={edge.broken ? "url(#mirror-arrow-broken)" : "url(#mirror-arrow)"}
                    />
                  ))}
                  <defs>
                    <marker
                      id="mirror-arrow"
                      markerWidth="7"
                      markerHeight="7"
                      refX="6"
                      refY="3.5"
                      orient="auto"
                    >
                      <path d="M0 0 L7 3.5 L0 7 z" fill="var(--muted-text)" />
                    </marker>
                    <marker
                      id="mirror-arrow-broken"
                      markerWidth="7"
                      markerHeight="7"
                      refX="6"
                      refY="3.5"
                      orient="auto"
                    >
                      <path d="M0 0 L7 3.5 L0 7 z" fill="var(--critical)" />
                    </marker>
                  </defs>
                </svg>

                {layout.nodes.map((node) => {
                  const count = countsByUrl[node.url] ?? 0;
                  const selected = selectedUrl === node.url;
                  const broken = node.state === "failed" || node.state === "blocked";
                  return (
                    <button
                      key={node.url}
                      type="button"
                      onClick={() => onSelect?.(node.url)}
                      aria-pressed={selected}
                      aria-label={`${node.path}, ${nodeStateLabel(node.state)}${count > 0 ? `, ${count} findings` : ""}`}
                      title={node.url}
                      style={{ left: node.x, top: node.y }}
                      className={`absolute z-10 w-[130px] -translate-x-1/2 -translate-y-1/2 rounded-lg border px-2.5 py-2 text-left shadow-md transition sm:w-[150px] ${
                        broken
                          ? "border-critical/40 bg-secondary"
                          : selected
                            ? "border-primary/60 bg-card"
                            : "border-border bg-card/95 hover:border-primary/35"
                      }`}
                    >
                      <span className="flex items-center gap-1.5">
                        <span
                          aria-hidden="true"
                          data-state={node.state}
                          className={`node-mark ${nodeStateDot(node.state)}`}
                        />
                        <span className="truncate font-mono text-[10px] font-semibold">
                          {shortPath(node.url)}
                        </span>
                        {count > 0 && (
                          <span
                            className="ml-auto shrink-0 rounded bg-secondary px-1 font-mono text-[8px] text-foreground"
                            aria-hidden="true"
                          >
                            {count}
                          </span>
                        )}
                      </span>
                      <span className="mt-1 block truncate text-[8px] text-muted-foreground sm:text-[9px]">
                        {nodeStateLabel(node.state)}
                        {node.statusCode !== null ? ` · ${node.statusCode}` : ""}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </>
      )}
      <div className="mt-2.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-[9px] text-muted-foreground">
        {(["scanned", "discovered", "failed", "blocked", "limited"] as const).map((state) => (
          <span key={state} className="flex items-center gap-1">
            <i
              aria-hidden="true"
              data-state={state}
              className={`node-mark ${nodeStateDot(state)}`}
            />
            {state === "blocked" ? "Blocked by policy" : nodeStateLabel(state)}
          </span>
        ))}
        <span className="flex items-center gap-1">
          <ArrowRight className="size-3" /> {layout.columns} BFS{" "}
          {layout.columns === 1 ? "level" : "levels"} · {graph.edges.length} edges
        </span>
      </div>
    </div>
  );
}
