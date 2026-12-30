import {
  Component,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { Pause, Play } from "lucide-react";
import type { RingScrollState } from "./ring";

const Ring = lazy(() => import("./ring"));

// A blocked graphics driver or failed optional chunk must leave the URL
// field, navigation and the still image available.
class SceneBoundary extends Component<{ children: ReactNode; fallback: () => void }> {
  override state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  override componentDidCatch() {
    this.props.fallback();
  }
  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

export function MirrorHeroScene({
  scrollState,
}: {
  scrollState?: RefObject<RingScrollState> | undefined;
}) {
  const stage = useRef<HTMLDivElement>(null);
  const aim = useRef({ x: 0, y: 0 });
  const [visible, setVisible] = useState(false);
  const [available, setAvailable] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  const [paused, setPaused] = useState(false);
  const show = useCallback(() => setReady(true), []);
  const fallback = useCallback(() => setFailed(true), []);
  useEffect(() => {
    const host = stage.current;
    if (
      !host ||
      !window.WebGL2RenderingContext ||
      !window.IntersectionObserver ||
      !window.ResizeObserver
    )
      return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const device = navigator as Navigator & {
      deviceMemory?: number;
      connection?: { saveData?: boolean };
    };
    if (device.connection?.saveData || (device.deviceMemory ?? 8) <= 2) return;
    let inView = false;
    const update = () => {
      const active = inView && !document.hidden && !motion.matches;
      setVisible(active);
      setAvailable(!motion.matches);
      if (motion.matches) {
        setLoaded(false);
        setReady(false);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry?.isIntersecting ?? false;
      update();
    });
    observer.observe(host);
    update();
    document.addEventListener("visibilitychange", update);
    motion.addEventListener("change", update);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", update);
      motion.removeEventListener("change", update);
    };
  }, []);
  const live = loaded && !failed;
  const interactive = live && ready;
  return (
    <div className="logo-stage" ref={stage} data-ready={interactive}>
      <div className="studio-lights" aria-hidden="true" />
      <div className="ring-shadow" aria-hidden="true" />
      <div className="ring-poster" aria-hidden="true" />
      <div
        className="chrome-model"
        aria-hidden="true"
        onPointerMove={(event) => {
          if (paused || event.pointerType === "touch") return;
          const rect = event.currentTarget.getBoundingClientRect();
          aim.current.x = (2 * (event.clientX - rect.left)) / rect.width - 1;
          aim.current.y = (2 * (event.clientY - rect.top)) / rect.height - 1;
        }}
        onPointerLeave={() => {
          aim.current.x = 0;
          aim.current.y = 0;
        }}
      >
        {live && (
          <SceneBoundary fallback={fallback}>
            <Suspense fallback={null}>
              <Ring
                aim={aim.current}
                scrollState={scrollState}
                running={visible && !paused}
                onFrame={show}
                onFallback={fallback}
              />
            </Suspense>
          </SceneBoundary>
        )}
      </div>
      {available && !failed && (
        <button
          type="button"
          className="motion-button"
          onClick={() => {
            if (!loaded) setLoaded(true);
            else if (ready) setPaused((value) => !value);
          }}
          aria-disabled={loaded && !ready}
          aria-label={
            loaded && !ready
              ? "Loading sculpture animation"
              : !loaded || paused
                ? "Play sculpture animation"
                : "Pause sculpture animation"
          }
        >
          {!loaded || paused || !ready ? (
            <Play size={12} fill="currentColor" />
          ) : (
            <Pause size={12} fill="currentColor" />
          )}
        </button>
      )}
    </div>
  );
}
