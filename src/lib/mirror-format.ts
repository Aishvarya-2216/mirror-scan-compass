/**
 * Presentation helpers for genuine backend data.
 *
 * Two rules shaped this file:
 *
 *  1. **Nothing is invented.** Every function formats a value the backend
 *     actually reported. There is no "estimated remaining time", no synthetic
 *     percentage, and no placeholder finding.
 *  2. **Anything from a scanned website is untrusted.** `safeExternalHref` and
 *     `pngDataUrl` are the only two ways this app turns scanned content into a
 *     link or an image source; React escapes text for us, but a `javascript:`
 *     href or a non-PNG data URL is a real risk and is filtered here.
 */

import type {
  BugFinding,
  Confidence,
  NavigationGraph,
  NodeState,
  Severity,
  Verification,
} from "./mirror-contracts";

/* ------------------------------------------------------------------ *
 * Labels
 * ------------------------------------------------------------------ */

export const SEVERITY_ORDER: Severity[] = ["critical", "high", "medium", "low", "info"];

const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "Critical",
  high: "High",
  medium: "Medium",
  low: "Low",
  info: "Info",
};

const SEVERITY_CLASS: Record<Severity, string> = {
  critical: "border-critical/25 bg-critical/10 text-critical",
  high: "border-critical/25 bg-critical/10 text-critical",
  medium: "border-warning/25 bg-warning/10 text-warning",
  low: "border-primary/25 bg-primary/10 text-primary",
  info: "border-border bg-secondary text-muted-foreground",
};

const SEVERITY_DOT: Record<Severity, string> = {
  critical: "bg-critical",
  high: "severity-high",
  medium: "severity-medium",
  low: "severity-low",
  info: "severity-info",
};

export function severityLabel(severity: Severity): string {
  return SEVERITY_LABEL[severity];
}

export function severityClass(severity: Severity): string {
  return SEVERITY_CLASS[severity];
}

export function severityDot(severity: Severity): string {
  return SEVERITY_DOT[severity];
}

export function severityRank(severity: Severity): number {
  const index = SEVERITY_ORDER.indexOf(severity);
  return index === -1 ? SEVERITY_ORDER.length : index;
}

const CATEGORY_LABEL: Record<string, string> = {
  broken_link: "Broken link",
  http_error: "HTTP error",
  javascript_exception: "JavaScript exception",
  network_failure: "Network failure",
  overlapping_elements: "Overlapping elements",
  obstructed_control: "Obstructed control",
  mobile_overflow: "Mobile overflow",
  missing_accessible_name: "Missing accessible name",
  keyboard_navigation: "Keyboard navigation",
  invisible_focus: "Invisible focus",
  form_validation: "Form validation",
  stuck_loading: "Stuck loading",
  slow_loading: "Slow loading",
  interrupted_journey: "Interrupted journey",
  repeated_interaction: "Repeated interaction",
};

/** Human copy for a detector category, falling back to the raw value. */
export function categoryLabel(category: string): string {
  return CATEGORY_LABEL[category] ?? category.replace(/_/g, " ");
}

export function confidenceLabel(confidence: Confidence): string {
  return confidence === "high" ? "High confidence" : confidence === "medium" ? "Medium confidence" : "Low confidence";
}

/**
 * The engine only ever *claims* a bug it can prove from evidence; low
 * confidence always downgrades to "suspected". The UI repeats that distinction
 * rather than flattening it.
 */
export function verificationLabel(verification: Verification): string {
  return verification === "confirmed" ? "Confirmed" : "Suspected";
}

const NODE_STATE_LABEL: Record<NodeState, string> = {
  discovered: "Discovered",
  scanned: "Scanned",
  failed: "Failed",
  blocked: "Blocked",
  limited: "Limit reached",
};

export function nodeStateLabel(state: NodeState): string {
  return NODE_STATE_LABEL[state];
}

export function nodeStateDot(state: NodeState): string {
  if (state === "failed") return "bg-critical";
  if (state === "blocked") return "bg-warning";
  if (state === "limited") return "bg-muted-foreground";
  if (state === "discovered") return "bg-primary/60";
  return "bg-success";
}

/* ------------------------------------------------------------------ *
 * Numbers and text
 * ------------------------------------------------------------------ */

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  if (ms < 60_000) return `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s`;
  const minutes = Math.floor(ms / 60_000);
  const seconds = Math.round((ms % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
}

/** Host and path of a URL, without ever throwing on hostile input. */
export function hostLabel(url: string): string {
  try {
    return new URL(url).host || url;
  } catch {
    return url;
  }
}

export function pathLabel(url: string): string {
  try {
    const parsed = new URL(url);
    return `${parsed.pathname}${parsed.search}`;
  } catch {
    return url;
  }
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

/* ------------------------------------------------------------------ *
 * Untrusted content
 * ------------------------------------------------------------------ */

/**
 * Only absolute http(s) links survive. Scanned pages can contain
 * `javascript:`, `data:` or `vbscript:` values in `href`s, and rendering one
 * as an anchor would execute it in MIRROR's own origin.
 */
export function safeExternalHref(value: string | null | undefined): string | null {
  if (typeof value !== "string" || value.trim() === "") return null;
  try {
    const parsed = new URL(value);
    if (parsed.username || parsed.password) return null;
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

/**
 * Turn a base64 viewport capture into a data URL, or `null` when it is not
 * something we are willing to render. The PNG signature (`iVBOR`) is required,
 * so an arbitrary payload cannot be smuggled in as an image source.
 */
export function pngDataUrl(value: string | null | undefined): string | null {
  if (typeof value !== "string" || !value.startsWith("iVBOR")) return null;
  return `data:image/png;base64,${value}`;
}

/* ------------------------------------------------------------------ *
 * Finding summaries
 * ------------------------------------------------------------------ */

export interface FindingCounts {
  total: number;
  bySeverity: Record<Severity, number>;
  confirmed: number;
  suspected: number;
  categories: { category: string; count: number }[];
  personas: string[];
  locations: string[];
}

export function countFindings(bugs: readonly BugFinding[]): FindingCounts {
  const bySeverity: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
  const categories = new Map<string, number>();
  const personas = new Set<string>();
  const locations = new Set<string>();
  let confirmed = 0;

  for (const bug of bugs) {
    bySeverity[bug.severity] += 1;
    categories.set(bug.category, (categories.get(bug.category) ?? 0) + 1);
    for (const persona of [bug.persona, ...bug.personas]) if (persona) personas.add(persona);
    for (const location of [bug.url, ...bug.locations]) if (location) locations.add(location);
    if (bug.verification === "confirmed") confirmed += 1;
  }

  return {
    total: bugs.length,
    bySeverity,
    confirmed,
    suspected: bugs.length - confirmed,
    categories: Array.from(categories, ([category, count]) => ({ category, count })).sort(
      (a, b) => b.count - a.count || a.category.localeCompare(b.category),
    ),
    personas: Array.from(personas),
    locations: Array.from(locations),
  };
}

/** Every JavaScript error the crawl actually observed, de-duplicated. */
export function collectJavascriptErrors(graphPages: readonly { url: string; javascript_errors: string[] }[]) {
  const seen = new Map<string, string>();
  for (const page of graphPages) for (const message of page.javascript_errors) if (!seen.has(message)) seen.set(message, page.url);
  return Array.from(seen, ([message, url]) => ({ message, url }));
}

/** Every failed network request the crawl actually observed. */
export function collectFailedRequests(
  graphPages: readonly { url: string; failed_requests: { url: string; method: string; status_code: number | null; error: string }[] }[],
) {
  const seen = new Map<string, { url: string; method: string; status_code: number | null; error: string; page: string }>();
  for (const page of graphPages) {
    for (const failed of page.failed_requests) {
      const key = `${failed.method} ${failed.url} ${failed.status_code ?? failed.error}`;
      if (!seen.has(key)) seen.set(key, { ...failed, page: page.url });
    }
  }
  return Array.from(seen.values());
}

/* ------------------------------------------------------------------ *
 * Navigation graph layout
 * ------------------------------------------------------------------ */

export interface GraphLayoutNode {
  url: string;
  depth: number;
  state: NodeState;
  statusCode: number | null;
  path: string;
  x: number;
  y: number;
}

export interface GraphLayoutEdge {
  from: string;
  to: string;
  path: string;
  /** The destination is a page the crawl could not load. */
  broken: boolean;
}

export interface GraphLayout {
  nodes: GraphLayoutNode[];
  edges: GraphLayoutEdge[];
  width: number;
  height: number;
  columns: number;
}

const LAYOUT_WIDTH = 760;
const LAYOUT_HEIGHT = 340;
const COLUMN_GAP = 190;
const ROW_GAP = 84;
const PADDING_X = 96;
const PADDING_Y = 56;

/**
 * Position the crawler's real nodes by BFS depth. Small graphs are laid out
 * directly; nothing is invented, so an empty graph simply renders empty.
 */
export function layoutGraph(graph: NavigationGraph): GraphLayout {
  const columns = new Map<number, GraphLayoutNode[]>();
  for (const node of graph.nodes) {
    const depth = Math.max(0, Math.min(node.depth, 12));
    const column = columns.get(depth) ?? [];
    column.push({
      url: node.url,
      depth,
      state: node.state,
      statusCode: node.status_code,
      path: pathLabel(node.url),
      x: 0,
      y: 0,
    });
    columns.set(depth, column);
  }

  const orderedDepths = Array.from(columns.keys()).sort((a, b) => a - b);
  const indexByDepth = new Map(orderedDepths.map((depth, index) => [depth, index]));
  const tallest = Math.max(1, ...orderedDepths.map((depth) => (columns.get(depth) ?? []).length));

  const nodes: GraphLayoutNode[] = [];
  for (const depth of orderedDepths) {
    const column = (columns.get(depth) ?? []).slice().sort((a, b) => a.path.localeCompare(b.path));
    const columnIndex = indexByDepth.get(depth) ?? 0;
    const step = Math.min(ROW_GAP, (LAYOUT_HEIGHT - 2 * PADDING_Y) / Math.max(1, column.length));
    const height = step * (column.length - 1);
    const top = (LAYOUT_HEIGHT - height) / 2;
    column.forEach((node, row) => {
      nodes.push({
        ...node,
        x: PADDING_X + columnIndex * COLUMN_GAP,
        y: top + row * step,
      });
    });
  }

  const positions = new Map(nodes.map((node) => [node.url, node]));
  const edges: GraphLayoutEdge[] = [];
  for (const edge of graph.edges) {
    const source = positions.get(edge.source);
    const target = positions.get(edge.target);
    if (!source || !target) continue;
    const midX = (source.x + target.x) / 2;
    edges.push({
      from: edge.source,
      to: edge.target,
      path: `M ${source.x + 8} ${source.y} C ${midX} ${source.y} ${midX} ${target.y} ${target.x - 8} ${target.y}`,
      broken: target.state === "failed" || target.state === "blocked",
    });
  }

  const width = Math.max(LAYOUT_WIDTH, PADDING_X * 2 + Math.max(0, orderedDepths.length - 1) * COLUMN_GAP);
  const height = Math.max(LAYOUT_HEIGHT, PADDING_Y * 2 + Math.max(0, tallest - 1) * ROW_GAP);

  return { nodes, edges, width, height, columns: orderedDepths.length };
}
