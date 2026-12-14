import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowRight, ArrowUpRight, Check, Globe2, Lock, Play, ShieldCheck, Terminal } from "lucide-react";

import { MirrorMetalButton } from "@/components/finish/metal";
import { ScrollReveal } from "@/components/finish/scroll-reveal";
import { SlicedText } from "@/components/finish/sliced-text";
import { rememberDraft } from "@/lib/scan-validation";

const CHAPTER_LABELS = ["01 · Discovery", "02 · Journey", "03 · Evidence", "04 · Regression"] as const;

export function ScrollProgressHud() {
  return (
    <aside className="story-hud" aria-label="Story progress">
      <div className="story-hud-meta">
        <span className="story-counter" data-chapter-counter>
          01 / 04
        </span>
        <span className="story-chapter-name" data-chapter-label>
          {CHAPTER_LABELS[0]}
        </span>
      </div>
      <div className="story-track" aria-hidden="true">
        <div className="story-track-fill" data-scroll-progress />
      </div>
    </aside>
  );
}

export function BrowserStackChapter() {
  return (
    <section
      className="story-chapter chapter-browser home-wrap"
      data-chapter="02"
      data-chapter-title={CHAPTER_LABELS[1]}
      aria-label="Autonomous browser journey"
    >
      <div className="chapter-header">
        <div className="kicker">
          <span className="signal" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          02 / 04 · Autonomous journey
        </div>
        <ScrollReveal>
          <h2>
            Follow every user <br />
            <em>journey</em> automatically.
          </h2>
        </ScrollReveal>
        <p className="chapter-lead">
          MIRROR navigates your live DOM like a real visitor—clicking links, testing states, and
          mapping every route in depth.
        </p>
      </div>

      <div className="stack-stage" data-stack-stage>
        <div className="browser-stack" data-browser-stack>
          {/* 3D Stack Motion trailing depth layers */}
          <div className="stack-card stack-card--back-2" data-stack-layer="2" aria-hidden="true">
            <div className="browser-chrome">
              <div className="browser-dots">
                <i />
                <i />
                <i />
              </div>
              <div className="browser-url">
                <Lock size={11} />
                <span>https://atelier.example/lookbook</span>
              </div>
            </div>
            <div className="stack-ghost-body" />
          </div>

          <div className="stack-card stack-card--back-1" data-stack-layer="1" aria-hidden="true">
            <div className="browser-chrome">
              <div className="browser-dots">
                <i />
                <i />
                <i />
              </div>
              <div className="browser-url">
                <Lock size={11} />
                <span>https://atelier.example/archive</span>
              </div>
            </div>
            <div className="stack-ghost-body" />
          </div>

          {/* Primary interactive-look browser mockup */}
          <div className="stack-card stack-card--front" data-stack-layer="0">
            <div className="browser-chrome">
              <div className="browser-dots" aria-hidden="true">
                <i />
                <i />
                <i />
              </div>
              <div className="browser-url">
                <Lock size={11} aria-hidden="true" />
                <span className="browser-url-base">https://atelier.example/</span>
                <span className="browser-url-target" data-url-target>
                  summer-offers
                </span>
              </div>
              <span className="browser-badge">MIRROR AGENT</span>
            </div>

            <div className="browser-viewport">
              <div className="mock-site-nav">
                <span className="mock-logo">ATELIER</span>
                <div className="mock-nav-links">
                  <span>Collection</span>
                  <span>Lookbook</span>
                  <span className="summer-offers-link" data-summer-link>
                    Summer offers
                    <ArrowUpRight size={13} aria-hidden="true" />
                  </span>
                </div>
              </div>

              <div className="mock-site-hero">
                <span className="mock-eyebrow">SEASON 04 · MONOCHROME EDIT</span>
                <div className="mock-title">Quiet forms in steel and stone.</div>
                <div className="mock-sub">
                  Explore seasonal pieces and curated archive releases.
                </div>
                <div className="mock-cta-row">
                  <span className="mock-pill">Browse archive</span>
                  <span className="mock-pill mock-pill--ghost">View catalog</span>
                </div>
              </div>

              <div className="mock-grid" aria-hidden="true">
                <div className="mock-tile" />
                <div className="mock-tile" />
                <div className="mock-tile" />
              </div>

              {/* Animated browser cursor clicking Summer offers */}
              <div className="sim-cursor" data-sim-cursor aria-hidden="true">
                <span className="cursor-ripple" data-cursor-ripple />
                <svg width="22" height="26" viewBox="0 0 22 26" fill="none">
                  <path
                    d="M2.5 2L19.5 13.5L11.2 15.2L14.8 22.8L11.6 24.3L8 16.7L2.5 21.5V2Z"
                    fill="#F5F5F5"
                    stroke="#050505"
                    strokeWidth="1.5"
                    strokeLinejoin="round"
                  />
                </svg>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function Metallic404Chapter() {
  return (
    <section
      className="story-chapter chapter-404 home-wrap"
      data-chapter="03"
      data-chapter-title={CHAPTER_LABELS[2]}
      aria-label="Broken route detection"
    >
      <div className="metallic-404-stage" data-404-stage>
        <div className="metallic-ambient-light" aria-hidden="true" />
        <div className="chapter-404-grid">
          <div className="chapter-404-visual">
            <div className="kicker">
              <span className="signal" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              03 / 04 · Broken route captured
            </div>
            <SlicedText text="404" slices={5} className="metallic-404-numeral" />
            <div className="evidence-strip" aria-label="Captured error trace">
              <span>GET /summer-offers</span>
              <span>HTTP 404</span>
              <span>Link: &quot;Summer offers&quot;</span>
            </div>
          </div>

          <div className="chapter-404-copy">
            <ScrollReveal>
              <h2>
                Every dead end, <br />
                caught with <em>proof</em>.
              </h2>
            </ScrollReveal>
            <p className="chapter-lead">
              When a navigation click lands on a missing route or console failure, MIRROR records the
              exact DOM step, network status, and screenshot evidence.
            </p>
            <div className="evidence-card">
              <div className="evidence-row">
                <span className="evidence-key">Trigger</span>
                <span className="evidence-val">click(&quot;a:has-text(&apos;Summer offers&apos;)&quot;)</span>
              </div>
              <div className="evidence-row">
                <span className="evidence-key">Response</span>
                <span className="evidence-val">404 Not Found · /summer-offers</span>
              </div>
              <div className="evidence-row">
                <span className="evidence-key">Verification</span>
                <span className="evidence-val">Confirmed · Reproducible</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const PLAYWRIGHT_LINES = [
  'import { test, expect } from "@playwright/test";',
  "",
  'test("summer offers link resolves without 404", async ({ page }) => {',
  '  await page.goto("https://atelier.example/");',
  '  await page.getByRole("link", { name: "Summer offers" }).click();',
  "  await expect(page).toHaveURL(/\\/summer-offers/);",
  '  await expect(page.locator("main")).not.toContainText("404");',
  "});",
] as const;

export function RegressionEditorChapter() {
  return (
    <section
      className="story-chapter chapter-regression home-wrap"
      data-chapter="04"
      data-chapter-title={CHAPTER_LABELS[3]}
      aria-label="Playwright regression export"
    >
      <div className="chapter-regression-grid">
        <div className="chapter-regression-copy">
          <div className="kicker">
            <span className="signal" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            04 / 04 · Regression suite
          </div>
          <ScrollReveal>
            <h2>
              Turn every finding <br />
              into a <em>Playwright</em> test.
            </h2>
          </ScrollReveal>
          <p className="chapter-lead">
            Export deterministic, readable Playwright specs directly from any captured failure—ready
            to run in CI before the next deploy.
          </p>
          <Link to="/results" className="report-link">
            Inspect sample test output <ArrowUpRight size={17} />
          </Link>
        </div>

        <div className="editor-3d-stage" data-editor-stage>
          <div className="editor-3d-card" data-editor-card>
            <div className="editor-topbar">
              <div className="editor-file">
                <Terminal size={13} aria-hidden="true" />
                <span>tests/summer-offers.spec.ts</span>
              </div>
              <span className="editor-status">
                <Check size={12} aria-hidden="true" />
                Playwright · Ready
              </span>
            </div>
            <div className="editor-body" role="region" aria-label="Generated Playwright test">
              {PLAYWRIGHT_LINES.map((line, idx) => (
                <div className="code-line" data-code-line key={idx}>
                  <span className="code-ln" aria-hidden="true">
                    {String(idx + 1).padStart(2, "0")}
                  </span>
                  <code className="code-text">{line || "\u00A0"}</code>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function ScanPortalFinale() {
  const [targetUrl, setTargetUrl] = useState("");
  const navigate = useNavigate();

  function handleLaunch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = targetUrl.trim();
    if (value) rememberDraft(value);
    void navigate({ to: "/scan/new", search: { url: undefined } });
  }

  return (
    <section className="scan-portal home-wrap" data-scan-portal aria-label="Launch website scan">
      <div className="scan-portal-frame">
        <div className="kicker">
          <span className="signal" aria-hidden="true">
            <i />
            <i />
            <i />
          </span>
          Start scanning
        </div>
        <ScrollReveal>
          <h2>
            See what your users <br />
            run into <em>first</em>.
          </h2>
        </ScrollReveal>
        <p className="chapter-lead">
          Enter an approved URL to open the workbench, or run the reviewed fixture to watch MIRROR
          explore in real time.
        </p>
        <form className="scan-bar portal-scan-bar" onSubmit={handleLaunch}>
          <Globe2 size={20} aria-hidden="true" />
          <input
            aria-label="Destination domain"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            placeholder="https://your-approved-site.example"
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
          />
          <MirrorMetalButton>
            Launch scan <ArrowRight size={17} />
          </MirrorMetalButton>
        </form>
        <div className="under-scan portal-under-scan">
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
    </section>
  );
}
