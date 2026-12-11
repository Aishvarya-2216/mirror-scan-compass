import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";
import { AlertTriangle, ArrowDown, ArrowRight, Check, ChevronDown, CircleAlert, CircleCheck, Clipboard, Code2, ExternalLink, FileCode2, GitBranch, Info, MousePointer2, ShieldAlert, TerminalSquare } from "lucide-react";

import { AppShell, PageHeading, SectionLabel } from "@/components/mirror-ui";
import { displaySiteHost } from "@/lib/scan-validation";

const searchSchema = z.object({ site: z.string().optional() });

export const Route = createFileRoute("/results")({
  validateSearch: searchSchema,
  component: ResultsPage,
  head: () => ({
    meta: [
      { title: "Sample scan results — MIRROR" },
      { name: "description", content: "Inspect the sample navigation graph, findings, reproduction steps, and generated Playwright preview in MIRROR." },
      { property: "og:title", content: "Sample scan results — MIRROR" },
      { property: "og:description", content: "Inspect the sample navigation graph, findings, reproduction steps, and generated Playwright preview in MIRROR." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

type Severity = "High" | "Medium" | "Low";
type SampleIssue = { id: number; severity: Severity; title: string; route: string; summary: string; steps: string[]; code: string };

const sampleIssues: SampleIssue[] = [
  {
    id: 1,
    severity: "High",
    title: "Checkout button is covered by the sticky banner",
    route: "/checkout",
    summary: "The promotional banner overlaps the primary action at this viewport, preventing a user from continuing to payment.",
    steps: ["Open the cart with one item", "Scroll to the order summary", "Try to activate “Continue to checkout”"],
    code: `test("checkout action stays reachable", async ({ page }) => {\n  await page.goto("/cart");\n  await page.getByRole("button", { name: "Continue to checkout" }).click();\n  await expect(page).toHaveURL(/checkout/);\n});`,
  },
  {
    id: 2,
    severity: "Medium",
    title: "Invalid email has no visible feedback",
    route: "/account/login",
    summary: "The form accepts an invalid address but provides no clear message explaining what needs to change.",
    steps: ["Open the sign-in form", "Enter “hello” as the email address", "Submit the form and observe the response"],
    code: `test("login explains invalid email", async ({ page }) => {\n  await page.goto("/account/login");\n  await page.getByLabel("Email").fill("hello");\n  await page.getByRole("button", { name: "Sign in" }).click();\n  await expect(page.getByText("Enter a valid email address")).toBeVisible();\n});`,
  },
  {
    id: 3,
    severity: "Low",
    title: "Product image has no descriptive label",
    route: "/products/linen-shirt",
    summary: "A key product image is announced without useful context to visitors using assistive technology.",
    steps: ["Open the linen shirt product page", "Navigate to the main product image with a screen reader", "Check the announced image description"],
    code: `test("product image has a descriptive label", async ({ page }) => {\n  await page.goto("/products/linen-shirt");\n  await expect(page.getByRole("img", { name: "Linen shirt, front view" })).toBeVisible();\n});`,
  },
];

const journeyNodes = [
  { id: "home", title: "Home", route: "/", x: 7, y: 45, issueId: 3, state: "Visited" },
  { id: "product", title: "Product list", route: "/products", x: 34, y: 20, issueId: 3, state: "Visited" },
  { id: "login", title: "Sign in", route: "/account/login", x: 34, y: 72, issueId: 2, state: "Friction" },
  { id: "cart", title: "Cart", route: "/cart", x: 65, y: 45, issueId: 1, state: "Visited" },
  { id: "checkout", title: "Checkout", route: "/checkout", x: 88, y: 45, issueId: 1, state: "Blocked" },
];

const consoleMessages = [
  { type: "error", text: "Uncaught TypeError: Cannot read properties of null (reading 'focus')", source: "checkout.bundle.js:188" },
  { type: "warning", text: "Form submission prevented: invalid email format", source: "auth-form.js:42" },
  { type: "warning", text: "Image loaded without alt text", source: "product-card.tsx:91" },
];

function ResultsPage() {
  const search = Route.useSearch();
  const site = displaySiteHost(search.site);
  const [selectedId, setSelectedId] = useState(1);
  const [activeTab, setActiveTab] = useState<"findings" | "console">("findings");
  const [copied, setCopied] = useState(false);
  const issue = sampleIssues.find((entry) => entry.id === selectedId) ?? sampleIssues[0]!;
  const severityClass = issue.severity === "High" ? "text-critical bg-critical/10 border-critical/20" : issue.severity === "Medium" ? "text-warning bg-warning/10 border-warning/20" : "text-primary bg-primary/10 border-primary/20";

  async function copyTest() {
    try {
      await navigator.clipboard.writeText(issue.code);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <AppShell active="results">
      <PageHeading eyebrow="SAMPLE REPORT · DEC 10, 2026" title="Scan results" description="An interactive example of the report MIRROR is designed to produce. No live scan was run." action={<div className="flex items-center gap-2 rounded-lg border border-success/20 bg-success/5 px-3 py-2 text-xs"><span className="status-dot bg-success" /><span className="font-medium text-success">Sample complete</span><span className="hidden font-mono text-[10px] text-muted-foreground sm:inline">· 2m 18s</span></div>} />
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card/50 px-3.5 py-3 sm:px-4">
        <div className="flex min-w-0 items-center gap-2"><span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary"><FileCode2 className="size-3.5" /></span><span className="truncate text-sm font-medium">{site}</span><span className="hidden rounded border border-border bg-background px-2 py-0.5 font-mono text-[9px] text-muted-foreground sm:inline">SAMPLE</span></div>
        <div className="flex items-center gap-3 text-[10px] text-muted-foreground"><span className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-success" /> Desktop</span><span className="flex items-center gap-1.5"><span className="size-1.5 rounded-full bg-primary" /> 5 pages mapped</span><span className="hidden font-mono sm:inline">Standard depth</span></div>
      </div>

      <section className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <SummaryCard label="Pages explored" value="5" note="sample" icon={<GitBranch className="size-4" />} />
        <SummaryCard label="Findings" value="3" note="sample" icon={<ShieldAlert className="size-4" />} tone="warning" />
        <SummaryCard label="High severity" value="1" note="needs attention" icon={<CircleAlert className="size-4" />} tone="critical" />
        <SummaryCard label="Generated tests" value="3" note="Playwright preview" icon={<Code2 className="size-4" />} tone="success" />
      </section>

      <section className="mt-6 grid items-start gap-4 2xl:grid-cols-[1.15fr_0.85fr]">
        <article className="min-w-0 rounded-xl border border-border bg-card/60 p-4 sm:p-5">
          <SectionLabel trailing={<span className="flex items-center gap-1.5 font-mono text-[9px] text-muted-foreground"><MousePointer2 className="size-3" /> SELECT A NODE</span>}>Navigation graph</SectionLabel>
          <div className="relative h-[235px] overflow-hidden rounded-lg border border-border/75 bg-background/75 sm:h-[270px]">
            <div className="absolute inset-0 opacity-60" style={{ backgroundImage: "radial-gradient(var(--border) 0.8px, transparent 0.8px)", backgroundSize: "18px 18px" }} />
            <svg className="absolute inset-0 size-full" viewBox="0 0 700 260" preserveAspectRatio="none" fill="none" aria-hidden="true">
              <path d="M93 130 C150 130 173 53 239 53 M93 130 C150 130 173 207 239 207 M314 53 C383 53 391 130 462 130 M314 207 C383 207 391 130 462 130 M538 130 C574 130 595 130 630 130" stroke="var(--border)" strokeWidth="1.5" strokeDasharray="4 5" />
              <path d="M314 207 C383 207 391 130 462 130 M538 130 C574 130 595 130 630 130" stroke="var(--critical)" strokeWidth="1.8" strokeDasharray="5 5" />
            </svg>
            {journeyNodes.map((node) => {
              const active = selectedId === node.issueId;
              const blocked = node.state === "Blocked";
              return <button key={node.id} type="button" aria-label={`${node.title} ${node.route}, ${node.state}`} onClick={() => setSelectedId(node.issueId)} style={{ left: `${node.x}%`, top: `${node.y}%` }} className={`absolute z-10 w-[94px] -translate-x-1/2 -translate-y-1/2 rounded-lg border px-2.5 py-2 text-left shadow-md transition sm:w-[118px] ${blocked ? "border-critical/40 bg-critical/10" : active ? "border-primary/45 bg-card" : "border-border bg-card/95 hover:border-primary/35"}`}>
                <span className="flex items-center gap-1.5"><span className={`size-1.5 shrink-0 rounded-full ${blocked ? "bg-critical" : node.state === "Friction" ? "bg-warning" : "bg-success"}`} /><span className="truncate text-[9px] font-semibold sm:text-[10px]">{node.title}</span></span>
                <span className="mt-1 block truncate font-mono text-[8px] text-muted-foreground sm:text-[9px]">{node.route}</span>
                <span className={`mt-1.5 block text-[8px] sm:text-[9px] ${blocked ? "text-critical" : node.state === "Friction" ? "text-warning" : "text-muted-foreground"}`}>{node.state}</span>
              </button>;
            })}
            <div className="absolute bottom-2.5 left-3 flex items-center gap-3 rounded-md border border-border bg-card/90 px-2.5 py-1.5 text-[8px] text-muted-foreground sm:text-[9px]"><span className="flex items-center gap-1"><i className="size-1.5 rounded-full bg-success" /> Visited</span><span className="flex items-center gap-1"><i className="size-1.5 rounded-full bg-warning" /> Friction</span><span className="flex items-center gap-1"><i className="size-1.5 rounded-full bg-critical" /> Blocked</span></div>
          </div>
          <p className="mt-2 text-[9px] text-muted-foreground">Illustrative navigation map · nodes open their related sample finding.</p>
        </article>

        <article className="min-w-0 rounded-xl border border-border bg-card/60">
          <div className="flex items-center justify-between border-b border-border px-4 py-4 sm:px-5"><div><h2 className="text-sm font-semibold">Report details</h2><p className="mt-1 text-[10px] text-muted-foreground">Sample issues and browser output</p></div><div className="flex rounded-md border border-border bg-background p-0.5"><button type="button" onClick={() => setActiveTab("findings")} className={`rounded px-2.5 py-1.5 text-[10px] ${activeTab === "findings" ? "bg-secondary text-foreground" : "text-muted-foreground"}`}>Findings</button><button type="button" onClick={() => setActiveTab("console")} className={`rounded px-2.5 py-1.5 text-[10px] ${activeTab === "console" ? "bg-secondary text-foreground" : "text-muted-foreground"}`}>Console <span className="ml-1 font-mono text-critical">3</span></button></div></div>
          {activeTab === "findings" ? <div className="divide-y divide-border/70">
            {sampleIssues.map((entry) => <button key={entry.id} type="button" onClick={() => setSelectedId(entry.id)} className={`grid w-full grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 px-4 py-3 text-left transition hover:bg-secondary/25 sm:px-5 ${selectedId === entry.id ? "bg-primary/[0.045]" : ""}`}><span className={`rounded border px-1.5 py-1 font-mono text-[8px] font-medium ${entry.severity === "High" ? "border-critical/20 bg-critical/10 text-critical" : entry.severity === "Medium" ? "border-warning/20 bg-warning/10 text-warning" : "border-primary/20 bg-primary/10 text-primary"}`}>{entry.severity.toUpperCase()}</span><span className="min-w-0"><span className="block truncate text-[11px] font-medium">{entry.title}</span><span className="mt-1 block font-mono text-[9px] text-muted-foreground">{entry.route}</span></span><ChevronDown className="size-3.5 -rotate-90 text-muted-foreground" /></button>)}
          </div> : <div className="space-y-2 p-4 sm:p-5">{consoleMessages.map((message) => <div key={message.source} className="rounded-lg border border-border bg-background/70 p-3"><div className="flex items-start gap-2"><span className={message.type === "error" ? "mt-0.5 text-critical" : "mt-0.5 text-warning"}>{message.type === "error" ? <CircleAlert className="size-3.5" /> : <AlertTriangle className="size-3.5" />}</span><div className="min-w-0"><p className="break-words font-mono text-[9px] leading-4">{message.text}</p><p className="mt-1 font-mono text-[8px] text-muted-foreground">{message.source}</p></div></div></div>)}<p className="pt-1 text-[9px] text-muted-foreground">Console messages shown are illustrative demo output.</p></div>}
        </article>
      </section>

      <section className="mt-6 grid items-start gap-4 xl:grid-cols-[1fr_1fr]">
        <article className="min-w-0 rounded-xl border border-border bg-card/60 p-4 sm:p-5">
          <SectionLabel trailing={<span className="font-mono text-[9px] text-muted-foreground">SCREENSHOT · SAMPLE RECONSTRUCTION</span>}>Selected finding</SectionLabel>
          <div className="overflow-hidden rounded-lg border border-border bg-background">
            <div className="flex h-8 items-center gap-1.5 border-b border-border bg-secondary/35 px-3"><span className="size-1.5 rounded-full bg-critical/70" /><span className="size-1.5 rounded-full bg-warning/70" /><span className="size-1.5 rounded-full bg-success/70" /><div className="ml-2 flex h-5 min-w-0 flex-1 items-center rounded border border-border bg-background px-2 font-mono text-[8px] text-muted-foreground">{site}{issue.route}</div><ExternalLink className="ml-1 size-3 text-muted-foreground" /></div>
            <div className="grid min-h-[185px] grid-cols-[1fr_0.72fr] bg-card/50 p-4 sm:min-h-[200px] sm:p-5">
              <div className="flex flex-col justify-center border-r border-border pr-4">
                <span className="font-mono text-[8px] uppercase tracking-[0.12em] text-muted-foreground">Northstar · Cart</span><h3 className="mt-2 text-sm font-semibold sm:text-base">Your order</h3>
                <div className="mt-4 flex items-center gap-2"><div className="size-9 rounded-md bg-secondary" /><div><p className="text-[9px] font-medium">Everyday crew tee</p><p className="mt-1 text-[8px] text-muted-foreground">Natural / M</p></div><span className="ml-auto text-[9px]">$32.00</span></div>
                <div className="mt-4 flex justify-between border-t border-border pt-3 text-[9px]"><span className="text-muted-foreground">Total</span><span className="font-semibold">$32.00</span></div>
                <div className="relative mt-3"><button className="h-8 w-full rounded-md bg-primary text-[9px] font-semibold text-primary-foreground">Continue to checkout</button>{issue.id === 1 && <span className="absolute -bottom-1 left-[12%] right-[4%] h-3 rounded bg-warning/50 ring-2 ring-critical" />}</div>
              </div>
              <div className="flex flex-col items-center justify-center gap-3 px-3 text-center"><div className={`flex size-9 items-center justify-center rounded-full ${issue.severity === "High" ? "bg-critical/10 text-critical" : issue.severity === "Medium" ? "bg-warning/10 text-warning" : "bg-primary/10 text-primary"}`}>{issue.severity === "High" ? <ShieldAlert className="size-4" /> : issue.severity === "Medium" ? <AlertTriangle className="size-4" /> : <Info className="size-4" />}</div><span className="font-mono text-[8px] uppercase tracking-[0.1em] text-muted-foreground">{issue.severity} severity</span><span className="text-[9px] leading-4 text-muted-foreground">{issue.title}</span></div>
            </div>
          </div>
          <div className="mt-4 rounded-lg border border-border bg-background/60 p-3.5"><div className="flex items-start gap-2"><span className={`mt-0.5 ${issue.severity === "High" ? "text-critical" : issue.severity === "Medium" ? "text-warning" : "text-primary"}`}><Info className="size-3.5" /></span><div><p className="text-xs font-semibold">{issue.title}</p><p className="mt-1.5 text-[10px] leading-5 text-muted-foreground">{issue.summary}</p></div></div><div className="mt-3 border-t border-border pt-3"><p className="mb-2 text-[10px] font-medium">Reproduction steps</p><ol className="space-y-1.5">{issue.steps.map((step, index) => <li key={step} className="flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><span className="font-mono text-[9px] text-primary">0{index + 1}</span>{step}</li>)}</ol></div></div>
        </article>

        <article className="min-w-0 overflow-hidden rounded-xl border border-border bg-card/60">
          <div className="flex items-center justify-between border-b border-border px-4 py-4 sm:px-5"><div><div className="flex items-center gap-2"><span className="flex size-7 items-center justify-center rounded-md bg-primary/10 text-primary"><TerminalSquare className="size-3.5" /></span><h2 className="text-sm font-semibold">Generated Playwright test</h2></div><p className="mt-1.5 text-[10px] text-muted-foreground">A preview for your future test suite</p></div><button type="button" onClick={() => void copyTest()} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-[10px] text-muted-foreground transition hover:text-foreground">{copied ? <Check className="size-3.5 text-success" /> : <Clipboard className="size-3.5" />}{copied ? "Copied" : "Copy"}</button></div>
          <div className="overflow-x-auto bg-[#0c0d12] p-4 sm:p-5"><div className="mb-3 flex items-center justify-between font-mono text-[9px] text-muted-foreground"><span>checkout.spec.ts</span><span>TypeScript · demo</span></div><pre className="min-w-[420px] whitespace-pre-wrap font-mono text-[10px] leading-6 text-foreground/85 sm:text-[11px]"><code>{issue.code}</code></pre></div>
          <div className="flex items-start gap-2 border-t border-border bg-primary/[0.035] px-4 py-3 sm:px-5"><Info className="mt-0.5 size-3.5 shrink-0 text-primary" /><p className="text-[10px] leading-4 text-muted-foreground">Illustrative test code only. It has not been executed against a website.</p></div>
          <div className="flex items-center justify-between gap-3 px-4 py-3 sm:px-5"><span className="text-[10px] text-muted-foreground">Want to configure your own sample?</span><a href="/scan/new" className="inline-flex shrink-0 items-center gap-1 text-[10px] font-medium text-primary">New scan <ArrowRight className="size-3" /></a></div>
        </article>
      </section>
      <div className="mt-6 flex items-start gap-2 rounded-lg border border-warning/20 bg-warning/5 px-3.5 py-3 text-[10px] leading-5 text-muted-foreground"><Info className="mt-0.5 size-3.5 shrink-0 text-warning" /><p>All findings, durations, screenshots, browser messages, and test code on this page are mock content. No website was visited. <span className="font-medium text-foreground">Use this screen to explore the intended report experience.</span></p><ArrowDown className="ml-auto mt-0.5 hidden size-3.5 shrink-0 text-muted-foreground sm:block" /></div>
    </AppShell>
  );
}

function SummaryCard({ label, value, note, icon, tone = "primary" }: { label: string; value: string; note: string; icon: React.ReactNode; tone?: "primary" | "warning" | "critical" | "success" }) {
  const toneClass = tone === "warning" ? "bg-warning/10 text-warning" : tone === "critical" ? "bg-critical/10 text-critical" : tone === "success" ? "bg-success/10 text-success" : "bg-primary/10 text-primary";
  return <div className="rounded-xl border border-border bg-card/60 p-4"><div className="flex items-center justify-between gap-2"><p className="text-[10px] text-muted-foreground sm:text-xs">{label}</p><span className={`flex size-7 items-center justify-center rounded-md ${toneClass}`}>{icon}</span></div><div className="mt-3 flex items-baseline gap-2"><span className="font-mono text-2xl font-medium">{value}</span><span className="text-[9px] text-muted-foreground">{note}</span></div></div>;
}