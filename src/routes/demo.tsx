import { useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowUpRight, CheckCircle2, Shield, Terminal } from "lucide-react";

import { AppShell } from "@/components/mirror-ui";
import {
  CodeBlock,
  DemoDataBadge,
  Pill,
  SectionCard,
  SeverityBadge,
  VerificationBadge,
} from "@/components/mirror-bits";
import { NavGraph } from "@/components/nav-graph";
import { SAMPLE_RUN } from "@/lib/demo-data";

export const Route = createFileRoute("/demo")({
  component: PublicDemoPage,
  head: () => ({
    meta: [{ title: "MIRROR — Public Recruiter Demonstration" }],
  }),
});

function PublicDemoPage() {
  const [selectedUrl, setSelectedUrl] = useState(SAMPLE_RUN.crawl.start_url);
  const bugs = SAMPLE_RUN.crawl.bugs;
  const code = SAMPLE_RUN.suite?.playwright_source;

  return (
    <AppShell active="results">
      <div className="space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-5">
          <div className="space-y-1.5">
            <h1 className="text-2xl font-semibold tracking-tight">Public Recruiter Demonstration</h1>
            <p className="text-xs text-muted-foreground">
              Isolated interactive showcase using reviewed fixture data. Private scanning and site
              registries remain locked.
            </p>
          </div>
          <Link
            to="/results"
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-muted-foreground transition hover:text-foreground"
          >
            Full sample report <ArrowUpRight className="size-3.5" />
          </Link>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <DemoDataBadge />
          <Pill className="border-border bg-secondary text-foreground">
            <Shield className="size-3" /> Isolated from private scanner
          </Pill>
          <Pill className="border-border bg-secondary text-foreground">
            8 / 8 buggy reproduced · 8 / 8 corrected passed
          </Pill>
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <SectionCard className="p-5 space-y-4">
            <h2 className="text-sm font-semibold">1. Evidence-backed findings ({bugs.length})</h2>
            <ul className="space-y-2.5 text-xs">
              {bugs.map((bug) => (
                <li
                  key={bug.fingerprint}
                  className="rounded-lg border border-border bg-background/60 p-3 space-y-1.5"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={bug.severity} />
                    <VerificationBadge verification={bug.verification} />
                    <span className="font-medium text-foreground">{bug.title}</span>
                  </div>
                  <p className="text-muted-foreground">{bug.description}</p>
                </li>
              ))}
            </ul>
          </SectionCard>

          <SectionCard className="p-5 space-y-4">
            <h2 className="text-sm font-semibold">2. Crawled navigation graph</h2>
            <NavGraph
              graph={SAMPLE_RUN.crawl.graph}
              onSelect={setSelectedUrl}
              selectedUrl={selectedUrl}
            />
            <p className="font-mono text-[11px] text-muted-foreground">
              Selected node: {selectedUrl}
            </p>
          </SectionCard>
        </div>

        {code && (
          <SectionCard className="p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold">
                <Terminal className="size-4 text-primary" /> 3. Generated Playwright regression test
              </h2>
              <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                <CheckCircle2 className="size-3.5 text-primary" /> Verified against buggy &amp;
                corrected fixtures
              </span>
            </div>
            <CodeBlock
              filename="mirror-regression.spec.ts"
              code={code}
              meta="Playwright · Controlled replay"
            />
          </SectionCard>
        )}
      </div>
    </AppShell>
  );
}
