import { useState } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Check,
  ChevronRight,
  CircleHelp,
  Fingerprint,
  GitBranch,
  Globe2,
  MousePointer2,
  ScanLine,
  ShieldCheck,
  Sparkles,
  TerminalSquare,
} from "lucide-react";

import { Brand } from "@/components/mirror-ui";
import { rememberDraft } from "@/lib/scan-validation";

export const Route = createFileRoute("/")({
  component: LandingPage,
  head: () => ({
    meta: [
      { title: "MIRROR — Your first users shouldn’t be your testers" },
      {
        name: "description",
        content: "See your website through a real user's eyes. Find friction, reproduce bugs, and ship with confidence.",
      },
      { property: "og:title", content: "MIRROR — Your first users shouldn’t be your testers" },
      {
        property: "og:description",
        content: "See your website through a real user's eyes. Find friction, reproduce bugs, and ship with confidence.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

function LandingPage() {
  const [url, setUrl] = useState("");
  const navigate = useNavigate();

  function openScan(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = url.trim();
    if (!value) return;
    rememberDraft(value);
    void navigate({ to: "/scan/new", search: { url: undefined } });
  }

  return (
    <div className="min-h-screen overflow-hidden bg-background text-foreground">
      <header className="relative z-10 mx-auto flex max-w-[1320px] items-center justify-between px-5 py-5 sm:px-8 lg:px-12">
        <Brand />
        <nav className="hidden items-center gap-8 text-sm text-muted-foreground md:flex" aria-label="Main navigation">
          <a href="#product" className="transition-colors hover:text-foreground">Product</a>
          <a href="#how-it-works" className="transition-colors hover:text-foreground">How it works</a>
          <span className="flex items-center gap-2"><span className="status-dot bg-success" /> Built for teams that ship</span>
        </nav>
        <div className="flex items-center gap-3">
          <Link to="/dashboard" className="hidden text-sm font-medium text-muted-foreground transition-colors hover:text-foreground sm:inline-flex">Open dashboard</Link>
          <Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground shadow-[0_8px_24px_-12px_var(--primary)] transition hover:brightness-110">
            Get started <ArrowRight className="size-4" />
          </Link>
        </div>
      </header>

      <main>
        <section className="hero-grid relative mx-auto grid max-w-[1320px] items-center gap-14 px-5 pb-20 pt-16 sm:px-8 md:pt-24 lg:grid-cols-[0.92fr_1.08fr] lg:gap-10 lg:px-12 lg:pb-28 lg:pt-24">
          <div className="relative z-10 max-w-[620px]">
            <div className="mb-7 inline-flex items-center gap-2 rounded-full border border-border bg-card/80 px-3 py-1.5 text-xs font-medium text-muted-foreground shadow-sm">
              <Sparkles className="size-3.5 text-primary" />
              <span>Autonomous quality assurance</span>
              <ChevronRight className="size-3.5" />
            </div>
            <h1 className="max-w-[660px] text-[clamp(3.2rem,7.2vw,6.35rem)] font-semibold leading-[0.98] tracking-[-0.065em]">
              Your first users <span className="text-muted-foreground">shouldn’t be your testers.</span>
            </h1>
            <p className="mt-7 max-w-[540px] text-base leading-7 text-muted-foreground sm:text-lg sm:leading-8">
              MIRROR moves through your site like a real person — finding the dead ends, broken flows, and tiny frustrations your checks miss.
            </p>
            <form onSubmit={openScan} className="mt-9 flex max-w-[570px] flex-col gap-2 rounded-xl border border-border bg-card p-2 shadow-[0_18px_70px_-38px_oklch(0.06_0.02_270_/_0.9)] sm:flex-row sm:items-center">
              <label className="flex min-w-0 flex-1 items-center gap-3 px-3">
                <Globe2 className="size-4 shrink-0 text-muted-foreground" />
                <span className="sr-only">Website URL</span>
                <input
                  aria-label="Website URL"
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="Enter your website URL"
                  className="h-11 min-w-0 flex-1 bg-transparent text-sm outline-hidden placeholder:text-muted-foreground/70"
                />
              </label>
              <button type="submit" className="inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg bg-primary px-5 text-sm font-semibold text-primary-foreground transition hover:brightness-110">
                Explore MIRROR <ArrowRight className="size-4" />
              </button>
            </form>
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-muted-foreground">
              <span className="flex items-center gap-1.5"><ShieldCheck className="size-3.5 text-success" /> No setup required</span>
              <span className="flex items-center gap-1.5"><CircleHelp className="size-3.5" /> Runs locally on reviewed fixtures or an approved target</span>
            </div>
            <div className="mt-12 flex items-center gap-4 border-t border-border/70 pt-6">
              <div className="flex -space-x-2" aria-hidden="true">
                <span className="flex size-8 items-center justify-center rounded-full border-2 border-background bg-primary/20 text-[10px] font-semibold text-primary">QA</span>
                <span className="flex size-8 items-center justify-center rounded-full border-2 border-background bg-success/15 text-[10px] font-semibold text-success">DX</span>
                <span className="flex size-8 items-center justify-center rounded-full border-2 border-background bg-warning/15 text-[10px] font-semibold text-warning">PM</span>
              </div>
              <p className="text-xs leading-5 text-muted-foreground">For the people who care about every<br className="sm:hidden" /> click before your customers do.</p>
            </div>
          </div>

          <div className="relative mx-auto w-full max-w-[650px] lg:ml-auto">
            <div className="absolute -inset-8 rounded-[40px] bg-primary/10 blur-3xl" />
            <div className="relative overflow-hidden rounded-2xl border border-border/90 bg-card shadow-[0_35px_110px_-42px_oklch(0.02_0.02_270_/_0.95)]">
              <div className="flex items-center justify-between border-b border-border bg-card/90 px-4 py-3 sm:px-5">
                <div className="flex items-center gap-2.5">
                  <div className="flex gap-1.5" aria-hidden="true"><i className="size-2 rounded-full bg-critical/80" /><i className="size-2 rounded-full bg-warning/80" /><i className="size-2 rounded-full bg-success/80" /></div>
                  <span className="ml-2 font-mono text-[10px] text-muted-foreground sm:text-xs">mirror / session explorer</span>
                </div>
                <span className="flex items-center gap-1.5 rounded-full border border-border bg-secondary/40 px-2.5 py-1 text-[10px] font-medium text-muted-foreground"><span className="status-dot bg-primary/60" /> ILLUSTRATIVE</span>
              </div>
              <div className="grid min-h-[380px] grid-cols-[1fr_170px] sm:min-h-[440px] sm:grid-cols-[1fr_205px]">
                <div className="relative overflow-hidden border-r border-border bg-background/70 p-4 sm:p-6">
                  <div className="mb-5 flex items-center justify-between">
                    <div><p className="text-xs font-medium">User journey map</p><p className="mt-1 font-mono text-[10px] text-muted-foreground">shop.example.test</p></div>
                    <span className="font-mono text-[10px] text-muted-foreground">4 pages</span>
                  </div>
                  <div className="relative h-[260px] sm:h-[310px]">
                    <svg className="absolute inset-0 size-full" viewBox="0 0 430 290" fill="none" aria-hidden="true">
                      <path d="M91 141 C137 141 140 70 191 70 M91 141 C139 141 145 215 191 215 M245 70 C290 70 290 139 337 139 M245 215 C290 215 293 139 337 139" stroke="var(--border)" strokeWidth="1.5" strokeDasharray="4 5" />
                      <path d="M91 141 C137 141 140 70 191 70 M245 70 C290 70 290 139 337 139" stroke="var(--primary)" strokeWidth="2" />
                      <circle cx="137" cy="112" r="3" fill="var(--primary)" /><circle cx="290" cy="104" r="3" fill="var(--primary)" />
                    </svg>
                    <div className="journey-node absolute left-[3%] top-[42%] w-[100px] -translate-y-1/2 sm:w-[120px]">
                      <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-2 shadow-lg"><Globe2 className="size-3.5 text-muted-foreground" /><span className="truncate text-[10px] font-medium sm:text-xs">Home</span></div>
                      <span className="mt-1.5 block pl-2 font-mono text-[9px] text-muted-foreground">/</span>
                    </div>
                    <div className="journey-node absolute left-[38%] top-[17%] w-[102px] -translate-y-1/2 sm:w-[125px]">
                      <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-2 shadow-lg"><MousePointer2 className="size-3.5 text-primary" /><span className="truncate text-[10px] font-medium sm:text-xs">Product</span></div>
                      <span className="mt-1.5 block pl-2 font-mono text-[9px] text-muted-foreground">/products/all</span>
                    </div>
                    <div className="journey-node absolute left-[38%] top-[75%] w-[102px] -translate-y-1/2 sm:w-[125px]">
                      <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-2.5 py-2 shadow-lg"><Fingerprint className="size-3.5 text-muted-foreground" /><span className="truncate text-[10px] font-medium sm:text-xs">Sign in</span></div>
                      <span className="mt-1.5 block pl-2 font-mono text-[9px] text-muted-foreground">/account/login</span>
                    </div>
                    <div className="journey-node absolute right-[1%] top-[42%] w-[102px] -translate-y-1/2 sm:w-[125px]">
                      <div className="flex items-center gap-2 rounded-lg border border-critical/40 bg-critical/5 px-2.5 py-2 shadow-[0_0_26px_-12px_var(--critical)]"><ArrowUpRight className="size-3.5 text-critical" /><span className="truncate text-[10px] font-medium sm:text-xs">Checkout</span></div>
                      <span className="mt-1.5 flex items-center gap-1 pl-2 font-mono text-[9px] text-critical"><span className="size-1.5 rounded-full bg-critical" /> friction found</span>
                    </div>
                  </div>
                  <div className="absolute bottom-4 left-4 flex items-center gap-2 rounded-md border border-border bg-card/95 px-2.5 py-2 text-[10px] text-muted-foreground sm:bottom-5 sm:left-6"><GitBranch className="size-3.5 text-primary" /> Paths explored <span className="font-mono text-foreground">12</span></div>
                </div>
                <div className="flex flex-col bg-card/70 p-3 sm:p-4">
                  <div className="flex items-center gap-2 border-b border-border pb-3"><div className="flex size-7 items-center justify-center rounded-md bg-critical/10 text-critical"><ScanLine className="size-3.5" /></div><div><p className="text-[10px] font-semibold sm:text-xs">Findings</p><p className="text-[9px] text-muted-foreground">Sample data</p></div></div>
                  <div className="mt-3 space-y-2">
                    <div className="rounded-lg border border-critical/20 bg-critical/5 p-2.5"><div className="flex items-center justify-between"><span className="font-mono text-[9px] font-medium text-critical">HIGH</span><ArrowUpRight className="size-3 text-critical" /></div><p className="mt-2 text-[10px] font-medium leading-4 sm:text-xs">Checkout button blocked</p><p className="mt-1 font-mono text-[9px] text-muted-foreground">/checkout</p></div>
                    <div className="rounded-lg border border-warning/20 bg-warning/5 p-2.5"><div className="flex items-center justify-between"><span className="font-mono text-[9px] font-medium text-warning">MEDIUM</span><ArrowDownRight className="size-3 text-warning" /></div><p className="mt-2 text-[10px] font-medium leading-4 sm:text-xs">Form gives no feedback</p><p className="mt-1 font-mono text-[9px] text-muted-foreground">/account/login</p></div>
                    <div className="rounded-lg border border-border bg-background/70 p-2.5"><div className="flex items-center justify-between"><span className="font-mono text-[9px] font-medium text-muted-foreground">LOW</span><Check className="size-3 text-success" /></div><p className="mt-2 text-[10px] font-medium leading-4 sm:text-xs">Missing image label</p><p className="mt-1 font-mono text-[9px] text-muted-foreground">/products/all</p></div>
                  </div>
                  <div className="mt-auto border-t border-border pt-3"><div className="flex items-center gap-1.5 text-[9px] text-muted-foreground"><TerminalSquare className="size-3.5" /> Playwright-ready steps</div><div className="mt-2 h-1 rounded-full bg-secondary"><div className="h-1 w-[72%] rounded-full bg-primary" /></div></div>
                </div>
              </div>
              <div className="flex items-center justify-between border-t border-border bg-background/60 px-4 py-3 sm:px-5">
                <span className="font-mono text-[9px] text-muted-foreground sm:text-[10px]">A glimpse of the product · illustrative demo</span>
                <span className="flex items-center gap-1.5 text-[9px] text-muted-foreground sm:text-[10px]"><span className="status-dot bg-primary" /> Journey mapped</span>
              </div>
            </div>
            <div className="absolute -bottom-5 -left-3 hidden items-center gap-3 rounded-xl border border-border bg-card px-4 py-3 shadow-xl sm:flex lg:-left-9"><div className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary"><ScanLine className="size-4" /></div><div><p className="text-xs font-semibold">One click to reproduce</p><p className="mt-0.5 text-[10px] text-muted-foreground">From friction to a test case</p></div></div>
          </div>
        </section>

        <section id="product" className="border-y border-border bg-card/35">
          <div className="mx-auto grid max-w-[1320px] gap-8 px-5 py-12 sm:px-8 md:grid-cols-[1.1fr_2fr] md:items-center lg:px-12">
            <p className="text-xs font-medium uppercase tracking-[0.16em] text-muted-foreground">Built to catch what checks can’t</p>
            <div className="grid grid-cols-2 gap-6 md:grid-cols-4 md:gap-8">
              <div><p className="font-mono text-xl font-medium tracking-tight sm:text-2xl">Human-like</p><p className="mt-1 text-xs text-muted-foreground">Not just happy paths</p></div>
              <div><p className="font-mono text-xl font-medium tracking-tight sm:text-2xl">Reproducible</p><p className="mt-1 text-xs text-muted-foreground">Every issue has steps</p></div>
              <div><p className="font-mono text-xl font-medium tracking-tight sm:text-2xl">Playwright</p><p className="mt-1 text-xs text-muted-foreground">Ready for your suite</p></div>
              <div><p className="font-mono text-xl font-medium tracking-tight sm:text-2xl">Always on</p><p className="mt-1 text-xs text-muted-foreground">Designed for every release</p></div>
            </div>
          </div>
        </section>

        <section id="how-it-works" className="mx-auto max-w-[1320px] px-5 py-20 sm:px-8 lg:px-12 lg:py-28">
          <div className="mb-10 flex flex-col justify-between gap-5 md:mb-14 md:flex-row md:items-end">
            <div><p className="font-mono text-xs uppercase tracking-[0.16em] text-primary">01 / A better first impression</p><h2 className="mt-4 max-w-xl text-3xl font-semibold tracking-[-0.045em] sm:text-5xl">Your users find the edge cases. <span className="text-muted-foreground">MIRROR finds them first.</span></h2></div>
            <p className="max-w-sm text-sm leading-6 text-muted-foreground">Explore behavior, not just code coverage. Get a clear trail from the first click to the bug you can fix.</p>
          </div>
          <div className="grid gap-3 md:grid-cols-3">
            <FeatureCard number="01" icon={<MousePointer2 className="size-4" />} title="Explore like a person" description="Impatient, confused, keyboard-only, and slow-network journeys reveal the awkward moments scripted checks rarely see." />
            <FeatureCard number="02" icon={<ScanLine className="size-4" />} title="See what went wrong" description="A visual journey map, severity-ranked findings, and console output make the problem easy to understand." />
            <FeatureCard number="03" icon={<TerminalSquare className="size-4" />} title="Ship the fix with confidence" description="Turn each finding into practical reproduction steps and a Playwright test you can bring into your workflow." />
          </div>
          <div className="mt-10 flex flex-col items-start justify-between gap-6 rounded-2xl border border-border bg-card p-6 sm:flex-row sm:items-center sm:p-9">
            <div><div className="flex items-center gap-2 text-xs font-medium text-primary"><Sparkles className="size-3.5" /> START WITH A DEMO</div><h3 className="mt-3 text-2xl font-semibold tracking-tight">See the whole story before you ship.</h3><p className="mt-2 text-sm text-muted-foreground">The demonstration runs a real crawl over two reviewed fixtures with known defects, then generates regression tests you can replay and download.</p></div>
            <Link to="/scan/new" search={{ url: undefined }} className="inline-flex h-11 shrink-0 items-center gap-2 rounded-lg border border-border bg-background px-4 text-sm font-medium transition hover:border-primary/40 hover:bg-primary/5">Open the workbench <ArrowRight className="size-4" /></Link>
          </div>
        </section>
      </main>
      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-[1320px] flex-col gap-4 px-5 py-6 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between sm:px-8 lg:px-12"><Brand compact /><span>© 2026 MIRROR · Website testing, with a little more empathy.</span><span className="font-mono">Local workspace · controlled environment</span></div>
      </footer>
    </div>
  );
}

function FeatureCard({ number, icon, title, description }: { number: string; icon: React.ReactNode; title: string; description: string }) {
  return (
    <article className="group rounded-xl border border-border bg-card/60 p-6 transition-colors hover:border-primary/35 hover:bg-card sm:p-7">
      <div className="flex items-center justify-between"><span className="font-mono text-[10px] text-muted-foreground">{number}</span><span className="flex size-8 items-center justify-center rounded-lg border border-border bg-background text-primary transition group-hover:border-primary/25 group-hover:bg-primary/10">{icon}</span></div>
      <h3 className="mt-9 text-lg font-semibold tracking-tight">{title}</h3>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">{description}</p>
    </article>
  );
}
