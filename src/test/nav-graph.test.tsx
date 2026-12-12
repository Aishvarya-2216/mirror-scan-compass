/**
 * Tests for the navigation graph (`src/components/nav-graph.tsx`).
 *
 * These assert that the graph the user sees comes from the crawler's own
 * `NavigationGraph`: one focusable control per real page, one drawn edge per
 * real hop, and a visible broken-link indicator where the crawl could not load
 * a destination. No node is ever synthesised.
 */

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { NavGraph } from "@/components/nav-graph";
import { TARGET, makeGraph } from "./mirror-fixtures";

describe("NavGraph", () => {
  it("explains an empty graph instead of drawing a placeholder one", () => {
    render(<NavGraph graph={{ nodes: [], edges: [] }} />);
    expect(screen.getByText("No pages discovered yet")).toBeInTheDocument();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
  });

  it("renders one accessible control per real page, with its crawl state", () => {
    render(<NavGraph graph={makeGraph()} countsByUrl={{ [`${TARGET}products`]: 2 }} />);

    expect(screen.getAllByRole("button")).toHaveLength(4);
    expect(screen.getByRole("button", { name: "/, Scanned" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "/products, Scanned, 2 findings" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "/offers/summer, Failed" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "/cart, Scanned" })).toBeInTheDocument();
  });

  it("draws one edge per real hop and marks the ones that could not be reached", () => {
    const { container } = render(<NavGraph graph={makeGraph()} />);
    expect(container.querySelectorAll("path[marker-end]")).toHaveLength(3);
    expect(container.querySelectorAll('path[marker-end="url(#mirror-arrow-broken)"]')).toHaveLength(1);
  });

  it("flags a failed destination visually, not only in its label", () => {
    render(<NavGraph graph={makeGraph()} />);
    expect(screen.getByRole("button", { name: "/offers/summer, Failed" }).className).toContain("border-critical/40");
  });

  it("reports the selected page to its caller and marks it pressed", () => {
    const onSelect = vi.fn();
    const { unmount } = render(<NavGraph graph={makeGraph()} onSelect={onSelect} />);

    fireEvent.click(screen.getByRole("button", { name: "/products, Scanned" }));
    expect(onSelect).toHaveBeenCalledWith(`${TARGET}products`);

    unmount();
    render(<NavGraph graph={makeGraph()} selectedUrl={`${TARGET}products`} />);
    expect(screen.getByRole("button", { name: "/products, Scanned" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "/cart, Scanned" })).toHaveAttribute("aria-pressed", "false");
  });

  it("survives a graph node whose URL is not a URL at all", () => {
    render(
      <NavGraph
        graph={{
          nodes: [{ url: "hovering", depth: 0, state: "discovered", status_code: null }],
          edges: [],
        }}
      />,
    );
    // pathLabel preserves malformed input. Only the compact visual path adds a slash.
    const node = screen.getByRole("button", { name: "hovering, Discovered" });
    expect(node).toHaveAttribute("title", "hovering");
    expect(node).toHaveTextContent("/hovering");
  });
});
