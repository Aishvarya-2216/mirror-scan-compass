import { useEffect, useRef } from "react";

// A small height field shared by all the ripples. The two buffers hold the
// previous and current water levels. Crossing waves add to one another.
function waterSurface(canvas: HTMLCanvasElement) {
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  // The browser smooths the result as it scales it to the viewport. Limit
  // the total work even on a large display or a high-density screen.
  const cell = Math.max(2.5, Math.sqrt((innerWidth * innerHeight) / 185000));
  const width = (canvas.width = Math.ceil(innerWidth / cell));
  const height = (canvas.height = Math.ceil(innerHeight / cell));
  const pixels = ctx.createImageData(width, height);
  let current = new Float32Array(width * height);
  let previous = new Float32Array(width * height);

  function drop(x: number, y: number, strength: number) {
    const radius = 5;
    for (let row = Math.max(1, y - radius); row <= Math.min(height - 2, y + radius); row++) {
      for (let col = Math.max(1, x - radius); col <= Math.min(width - 2, x + radius); col++) {
        const d = Math.hypot(col - x, row - y) / radius;
        if (d < 1) current[row * width + col]! -= strength * (1 + Math.cos(Math.PI * d)) * 0.5;
      }
    }
  }

  const step = () => {
    const data = pixels.data;
    // Discrete wave equation with damping. The outer edge absorbs energy.
    for (let y = 1; y < height - 1; y++) {
      for (let x = 1, i = y * width + 1; x < width - 1; x++, i++) {
        const l = current[i - 1]!,
          r = current[i + 1]!,
          u = current[i - width]!,
          d = current[i + width]!;
        const wave = (l + r + u + d) * 0.5 - previous[i]!;
        previous[i] = wave * (x < 4 || y < 4 || x >= width - 4 || y >= height - 4 ? 0.85 : 0.958);

        // The slope reflects a long silver light overhead. Use both dark
        // troughs and lit crests so a ripple can pass over chrome or black.
        const dx = l - r,
          dy = u - d;
        const energy = dx * dx + dy * dy;
        const light = (0.58 * dx + 0.81 * dy) / (1 + 0.25 * energy);
        const shine = energy / (energy + 1.7);
        const value = light > 0 ? 255 : 0;
        const offset = i * 4;
        data[offset] = data[offset + 1] = data[offset + 2] = value;
        data[offset + 3] = Math.min(90, Math.abs(light) * 53 + shine * 32);
      }
    }
    [previous, current] = [current, previous];
    ctx.putImageData(pixels, 0, 0);
  };

  let lastX = -1,
    lastY = -1;
  return {
    disturb(clientX: number, clientY: number) {
      const x = Math.round(clientX / cell),
        y = Math.round(clientY / cell);
      const distance = Math.hypot(x - lastX, y - lastY);
      if (lastX < 0 || distance > 60) drop(x, y, 5.2);
      else {
        // Fill in fast pointer paths without making event rate control wave
        // strength. Only the most recent pointer position is sampled per frame.
        const count = Math.min(6, Math.ceil(distance / 4));
        for (let n = 1; n <= count; n++) {
          drop(
            Math.round(lastX + ((x - lastX) * n) / count),
            Math.round(lastY + ((y - lastY) * n) / count),
            Math.min(2.2, distance * 0.45),
          );
        }
      }
      lastX = x;
      lastY = y;
    },
    step,
  };
}

export function MirrorWater() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const layer = canvas.current;
    const home = layer?.parentElement;
    if (!layer || !home) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)");
    let surface: ReturnType<typeof waterSurface>;
    let frame = 0;
    let lastTime = 0;
    let end = 0;
    let pointer: { x: number; y: number } | undefined;
    const stop = () => {
      cancelAnimationFrame(frame);
      frame = 0;
      pointer = undefined;
      surface = undefined;
      layer.width = layer.height = 1;
    };
    const draw = (time: number) => {
      if (!surface || time >= end) return stop();
      if (time - lastTime > 1000 / 65) {
        if (pointer) {
          surface.disturb(pointer.x, pointer.y);
          pointer = undefined;
        }
        surface.step();
        layer.style.opacity = String(Math.min(1, (end - time) / 450));
        lastTime = time;
      }
      frame = requestAnimationFrame(draw);
    };
    const move = (event: PointerEvent) => {
      if (event.pointerType !== "mouse" || event.buttons || reduce.matches || document.hidden)
        return;
      surface ??= waterSurface(layer);
      if (!surface) return;
      pointer = { x: event.clientX, y: event.clientY };
      end = performance.now() + 1600;
      if (!frame) frame = requestAnimationFrame(draw);
    };
    home.addEventListener("pointermove", move, { passive: true });
    window.addEventListener("resize", stop);
    window.addEventListener("scroll", stop, { passive: true });
    document.addEventListener("visibilitychange", stop);
    reduce.addEventListener("change", stop);
    return () => {
      stop();
      home.removeEventListener("pointermove", move);
      window.removeEventListener("resize", stop);
      window.removeEventListener("scroll", stop);
      document.removeEventListener("visibilitychange", stop);
      reduce.removeEventListener("change", stop);
    };
  }, []);
  return <canvas ref={canvas} className="mirror-water" aria-hidden="true" width="1" height="1" />;
}
