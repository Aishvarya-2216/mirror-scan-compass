import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MirrorWater } from "@/components/finish/water";

afterEach(() => {
  vi.restoreAllMocks();
});

function surface() {
  const draw = vi.fn();
  const context = {
    createImageData: (width: number, height: number) => ({
      data: new Uint8ClampedArray(width * height * 4),
    }),
    putImageData: draw,
  };
  const getContext = vi
    .spyOn(HTMLCanvasElement.prototype, "getContext")
    .mockReturnValue(context as unknown as CanvasRenderingContext2D);
  const frames = vi.spyOn(window, "requestAnimationFrame").mockReturnValue(1);
  const { container, unmount } = render(
    <main>
      <MirrorWater />
    </main>,
  );
  const home = container.querySelector("main")!;
  function move(pointerType: string, buttons = 0) {
    const event = new MouseEvent("pointermove", { clientX: 90, clientY: 80, buttons });
    Object.defineProperty(event, "pointerType", { value: pointerType });
    home.dispatchEvent(event);
  }
  return { draw, getContext, move, unmount, frames, canvas: container.querySelector("canvas")! };
}

describe("Landing page water", () => {
  it("does no drawing on touch, during selection or with reduced motion", () => {
    const { getContext, move, unmount } = surface();
    move("touch");
    move("mouse", 1);
    expect(getContext).not.toHaveBeenCalled();
    unmount();
    vi.spyOn(window, "matchMedia").mockReturnValue({ ...window.matchMedia(""), matches: true });
    const reduced = surface();
    reduced.move("mouse");
    expect(reduced.getContext).not.toHaveBeenCalled();
  });
  it("combines moves in one frame, draws visible ripples and stops at rest", () => {
    const { move, draw, canvas, frames } = surface();
    move("mouse");
    move("mouse");
    expect(frames).toHaveBeenCalledTimes(1);
    const start = performance.now();
    frames.mock.calls[0]![0](start + 30);
    expect(draw).toHaveBeenCalledTimes(1);
    const pixels: Uint8ClampedArray = draw.mock.calls[0]![0].data;
    expect(pixels.some((channel, i) => i % 4 === 3 && channel > 0)).toBe(true);
    frames.mock.calls[1]![0](start + 2000);
    expect(canvas.width).toBe(1);
    expect(frames).toHaveBeenCalledTimes(2);
  });
  it("cancels the animation and releases its buffer on navigation", () => {
    const cancel = vi.spyOn(window, "cancelAnimationFrame");
    const { move, unmount, canvas } = surface();
    move("mouse");
    expect(canvas.width).toBeGreaterThan(1);
    unmount();
    expect(cancel).toHaveBeenCalledWith(1);
    expect(canvas.width).toBe(1);
  });
});
