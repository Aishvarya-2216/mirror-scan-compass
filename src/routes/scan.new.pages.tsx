import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowRight, FlaskConical, LockKeyhole } from "lucide-react";

import { DemoDataBadge, SectionCard } from "@/components/mirror-bits";
import { AppShell, PageHeading } from "@/components/mirror-ui";

export const Route = createFileRoute("/scan/new/pages")({
  component: StaticScanWorkbench,
  head: () => ({
    meta: [
      { title: "Public demonstration — MIRROR" },
      {
        name: "description",
        content: "Explore a labelled example of a MIRROR inspection report.",
      },
    ],
  }),
});

export function StaticScanWorkbench() {
  return (
    <AppShell active="new-scan">
      <PageHeading
        eyebrow="PUBLIC DEMONSTRATION"
        title="Explore a MIRROR report"
        description="Review the navigation graph, filter findings, and inspect example evidence and regression tests."
      />
      <div className="grid items-start gap-5 md:grid-cols-[minmax(0,1fr)_320px]">
        <SectionCard className="space-y-4 p-5 sm:p-6">
          <div className="flex flex-wrap items-center gap-3">
            <FlaskConical className="size-5 text-primary" />
            <h2 className="text-sm font-semibold">Interactive sample report</h2>
            <DemoDataBadge />
          </div>
          <p className="text-sm leading-6 text-muted-foreground">
            The public demo uses an illustrative storefront report. Its findings and timing are
            examples you can explore in your browser.
          </p>
          <Link
            to="/results"
            className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground transition hover:brightness-110"
          >
            Open interactive sample report <ArrowRight className="size-4" />
          </Link>
        </SectionCard>
        <SectionCard className="space-y-3 p-5">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <LockKeyhole className="size-4 text-primary" /> Private inspection
          </h2>
          <p className="text-sm leading-6 text-muted-foreground">
            The authenticated deployment runs browser inspections of authorized websites over
            private HTTPS. Live scans and fresh fixture runs are available there.
          </p>
        </SectionCard>
      </div>
    </AppShell>
  );
}
