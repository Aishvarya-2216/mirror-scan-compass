import { lazy, Suspense } from "react";
import { useState, useRef, useEffect } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { ArrowRight, ArrowUpRight, Globe2, Menu, Play, Plus, ShieldCheck, X } from "lucide-react";

import { Brand } from "@/components/brand";
const MirrorWater = lazy(() =>
  import("@/components/finish/water").then((m) => ({ default: m.MirrorWater })),
);
import { MirrorHeroScene } from "@/components/finish/hero-scene";
import type { RingScrollState } from "@/components/finish/ring";
import { MirrorMetalButton } from "@/components/finish/metal";
import { MirrorGlassNavbar } from "@/components/finish/glass";
import { ScrollReveal } from "@/components/finish/scroll-reveal";
// The story chapters below the fold are split into their own chunks. The
// prerender stream waits for them so the HTML is complete; on the client React
// hydrates each boundary as its chunk arrives instead of blocking the first
// interactive frame on the whole story.
const loadChapter = () => import("@/components/finish/story-chapters");
const ScrollProgressHud = lazy(() => loadChapter().then((m) => ({ default: m.ScrollProgressHud })));
const BrowserStackChapter = lazy(() =>
  loadChapter().then((m) => ({ default: m.BrowserStackChapter })),
);
const Metallic404Chapter = lazy(() =>
  loadChapter().then((m) => ({ default: m.Metallic404Chapter })),
);
const RegressionEditorChapter = lazy(() =>
  loadChapter().then((m) => ({ default: m.RegressionEditorChapter })),
);
const ScanPortalFinale = lazy(() => loadChapter().then((m) => ({ default: m.ScanPortalFinale })));
import { rememberDraft } from "@/lib/scan-validation";
import { assetUrl } from "@/lib/asset";

export const Route = createFileRoute("/")({
  component: LandingPage,
  head: () => ({
    meta: [
      { title: "MIRROR — Autonomous website testing" },
      {
        name: "description",
        content:
          "Explore user journeys, inspect browser evidence and generate Playwright tests for your website.",
      },
      { property: "og:title", content: "MIRROR — Autonomous website testing" },
      { property: "og:type", content: "website" },
    ],
  }),
});

function SiteHeader() {
  const [expanded, setExpanded] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!expanded) return;
    function dismiss(event: PointerEvent) {
      if (
        event.target instanceof Node &&
        !menu.current?.contains(event.target) &&
        !trigger.current?.contains(event.target)
      )
        setExpanded(false);
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [expanded]);
  return (
    <header
      className="home-header"
      onKeyDown={(e) => {
        if (e.key === "Escape" && expanded) {
          setExpanded(false);
          trigger.current?.focus();
        }
      }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false);
      }}
    >
      <div className="home-wrap">
        <Brand />
        <MirrorGlassNavbar>
          <nav
            ref={menu}
            aria-label="Main navigation"
            id="home-navigation"
            data-open={expanded}
            onClick={() => setExpanded(false)}
          >
            <a href="#product">Product</a>
            <a href="#how-it-works">How it works</a>
            <Link to="/results">
              Sample report <ArrowUpRight size={14} />
            </Link>
            <Link className="mobile-dashboard" to="/dashboard">
              Dashboard <ArrowUpRight size={14} />
            </Link>
          </nav>
        </MirrorGlassNavbar>
        <div className="home-actions">
          <Link className="dash-action" to="/dashboard">
            Dashboard <ArrowUpRight size={15} />
          </Link>
          <Link className="metal-button new-scan" to="/scan/new" search={{ url: undefined }}>
            New scan <Plus size={16} />
          </Link>
          <button
            ref={trigger}
            className="nav-trigger"
            type="button"
            aria-controls="home-navigation"
            aria-expanded={expanded}
            aria-label={expanded ? "Close navigation" : "Open navigation"}
            onClick={() => {
              setExpanded(!expanded);
              if (!expanded)
                requestAnimationFrame(() =>
                  menu.current?.querySelector("a")?.focus({ preventScroll: true }),
                );
            }}
          >
            {expanded ? <X size={21} /> : <Menu size={21} />}
          </button>
        </div>
      </div>
    </header>
  );
}

const features = [
  ["Site mapping", "Trace links and uncover dead ends."],
  ["User simulation", "Simulate six types of users."],
  ["Bug detection", "Inspect errors with visual evidence."],
  ["Regression tests", "Export checks for Playwright."],
] as const;

// Small line drawings that share the same metal finish as the hero mark.
function WireIcon({ index }: { index: number }) {
  const strokes = Array.from({ length: 10 }, (_, i) => i);
  return (
    <svg
      viewBox="0 0 72 64"
      className="wire-icon"
      fill="none"
      stroke={`url(#steel-${index})`}
      strokeWidth="1.1"
      aria-hidden
    >
      <defs>
        <linearGradient id={`steel-${index}`} x1="0" y1="0" x2=".86" y2=".76">
          <stop stopColor="#787878" />
          <stop offset=".32" stopColor="#fff" />
          <stop offset=".72" stopColor="#888888" />
          <stop offset="1" stopColor="#e5e5e5" />
        </linearGradient>
      </defs>
      {index === 0 && (
        <g transform="rotate(-19 36 32)">
          <circle cx="36" cy="32" r="27" />
          {[7, 14, 21].map((r) => (
            <ellipse key={r} cx="36" cy="32" rx={r} ry="27" />
          ))}
          {[-18, -9, 0, 9, 18].map((d) => (
            <ellipse
              key={d}
              cx="36"
              cy={32 + d}
              rx={Math.sqrt(729 - d * d)}
              ry={5.5 - Math.abs(d) * 0.12}
            />
          ))}
        </g>
      )}
      {index === 1 &&
        strokes.map((i) => (
          <ellipse
            key={i}
            cx={21 + 3.3 * i}
            cy={37 - 1.1 * i}
            rx="14"
            ry="22"
            transform={`rotate(${i * 6 - 48} ${21 + 3.3 * i} ${37 - 1.1 * i})`}
          />
        ))}
      {index === 2 &&
        strokes.map((i) => (
          <path key={i} transform={`translate(0 ${i * 3.1})`} d="m36 4 29 14-29 14L7 18Z" />
        ))}
      {index === 3 &&
        strokes.map((i) => (
          <rect
            key={i}
            x="14"
            y="13"
            width="44"
            height="38"
            rx="8"
            transform={`rotate(${i * 8 - 34} 36 32)`}
          />
        ))}
    </svg>
  );
}

const steps = [
  [
    "Choose a starting point",
    "Pick a reviewed demo website or an approved target. You can enter an address here and review your settings before anything runs.",
  ],
  [
    "Follow a journey",
    "Run a demonstration to watch a browser follow links. Try keyboard navigation or a slow connection and compare what happens.",
  ],
  [
    "Review the evidence",
    "Open a finding to see the steps, screenshots and browser errors. Download supported Playwright tests to check a fix.",
  ],
];

function LandingPage() {
  const [url, setUrl] = useState("");
  const [waterEnabled, setWaterEnabled] = useState(false);
  const navigate = useNavigate();
  const root = useRef<HTMLDivElement>(null);
  const ringScrollState = useRef<RingScrollState>({ progress: 0 });
  useEffect(() => {
    const host = root.current;
    if (
      !host ||
      !window.IntersectionObserver ||
      matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    // The story director is only needed when readers begin scrolling.
    function startMotion() {
      window.removeEventListener("scroll", startMotion);
      void import("@/components/finish/editorial")
        .then((module) => {
          if (!disposed && host) cleanup = module.startEditorialMotion(host, ringScrollState);
        })
        .catch(() => {
          // The story stays readable if the optional enhancement fails.
        });
    }
    window.addEventListener("scroll", startMotion, { passive: true });
    return () => {
      window.removeEventListener("scroll", startMotion);
      disposed = true;
      cleanup?.();
    };
  }, []);

  function openScan(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = url.trim();
    if (value) rememberDraft(value);
    void navigate({ to: "/scan/new", search: { url: undefined } });
  }

  return (
    <div
      className="home"
      ref={root}
      onPointerOver={
        waterEnabled
          ? undefined
          : (event) => {
              if (
                event.pointerType === "mouse" &&
                !matchMedia("(prefers-reduced-motion: reduce)").matches
              ) {
                setWaterEnabled(true);
              }
            }
      }
    >
      {waterEnabled && (
        <Suspense fallback={null}>
          <MirrorWater />
        </Suspense>
      )}
      <Suspense fallback={null}>
        <ScrollProgressHud />
      </Suspense>
      <SiteHeader />
      <main>
        <div className="hero-sequence">
          <section className="hero" data-chapter="01">
            <div className="home-wrap hero-inner">
              <div className="hero-copy">
                <div className="kicker">
                  <span className="signal" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>{" "}
                  Autonomous website testing
                </div>
                <h1>
                  Catch bugs <br />
                  before <em>users</em> do.
                </h1>
                <p>
                  MIRROR tests your site like a real user, shows where things break, and turns
                  findings into Playwright tests.
                </p>
                <form className="scan-bar" onSubmit={openScan}>
                  <Globe2 size={20} aria-hidden="true" />
                  <input
                    aria-label="Website URL"
                    inputMode="url"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    placeholder="Enter your website URL"
                    value={url}
                    onChange={(e) => setUrl(e.target.value)}
                  />
                  <MirrorMetalButton>
                    Explore MIRROR <ArrowRight size={17} />
                  </MirrorMetalButton>
                </form>
                <div className="under-scan">
                  <Link to="/scan/new" search={{ url: undefined }}>
                    <span>
                      <Play size={9} fill="currentColor" />
                    </span>
                    Try a demo
                  </Link>
                  <span className="scope-note">
                    <ShieldCheck size={15} /> Approved sites only
                  </span>
                </div>
              </div>
              <MirrorHeroScene scrollState={ringScrollState} />
            </div>
          </section>
        </div>

        <section className="capabilities" id="product" aria-label="Product capabilities">
          <div className="home-wrap">
            {features.map(([title, detail], i) => (
              <article key={title}>
                <WireIcon index={i} />
                <div>
                  <h2>{title}</h2>
                  <p>{detail}</p>
                </div>
              </article>
            ))}
          </div>
        </section>

        <Suspense fallback={null}>
          <BrowserStackChapter />
        </Suspense>
        <Suspense fallback={null}>
          <Metallic404Chapter />
        </Suspense>
        <Suspense fallback={null}>
          <RegressionEditorChapter />
        </Suspense>

        <section className="how home-wrap" id="how-it-works">
          <div>
            <div className="kicker">
              <span className="signal" aria-hidden>
                <i />
                <i />
                <i />
              </span>
              How it works
            </div>
            <ScrollReveal>
              <h2>
                From first click
                <br />
                <span>to a repeatable test.</span>
              </h2>
            </ScrollReveal>
            <Link to="/results" className="report-link">
              View sample report <ArrowUpRight size={17} />
            </Link>
          </div>
          <div className="steps">
            {steps.map(([label, copy], i) => (
              <article key={label}>
                <span>0{i + 1}</span>
                <div>
                  <h3>{label}</h3>
                  <p>{copy}</p>
                </div>
              </article>
            ))}
          </div>
        </section>
      </main>
      <div className="home-wrap painted-mark" aria-hidden="true">
        <img src={assetUrl("mirror-paint.webp")} alt="" loading="lazy" width="1884" height="267" />
      </div>
      <Suspense fallback={null}>
        <ScanPortalFinale />
      </Suspense>
      <footer className="home-wrap home-footer">
        <Brand />
        <span>© 2026 MIRROR</span>
        <Link to="/scan/new" search={{ url: undefined }}>
          Open the workbench <ArrowUpRight size={16} />
        </Link>
      </footer>
    </div>
  );
}
