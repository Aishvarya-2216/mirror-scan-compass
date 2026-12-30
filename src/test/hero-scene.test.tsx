import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MirrorHeroScene } from "@/components/finish/hero-scene";

const { loadRing } = vi.hoisted(() => ({ loadRing: vi.fn() }));

vi.mock("@/components/finish/ring", async () => {
  loadRing();
  const { useEffect } = await import("react");
  return {
    default: function TestRing({ onFrame }: { onFrame: () => void }) {
      useEffect(() => onFrame(), [onFrame]);
      return <canvas data-testid="sculpture" />;
    },
  };
});

class TestIntersectionObserver {
  observe() {}
  disconnect() {}
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("renders the poster stage without graphics support", () => {
  vi.stubGlobal("WebGL2RenderingContext", undefined);
  const { container } = render(<MirrorHeroScene />);
  expect(container.querySelector(".logo-stage > .ring-poster")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /sculpture animation/i })).not.toBeInTheDocument();
  expect(loadRing).not.toHaveBeenCalled();
});

it("loads the 3D renderer on request and lets users pause it", async () => {
  vi.stubGlobal("WebGL2RenderingContext", class {});
  vi.stubGlobal("ResizeObserver", class {});
  vi.stubGlobal("IntersectionObserver", TestIntersectionObserver);
  const { container } = render(<MirrorHeroScene />);

  expect(container.querySelector(".ring-poster")).toBeInTheDocument();
  expect(loadRing).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Play sculpture animation" }));
  expect(await screen.findByTestId("sculpture")).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "Pause sculpture animation" }));
  expect(screen.getByRole("button", { name: "Play sculpture animation" })).toBeInTheDocument();
});
