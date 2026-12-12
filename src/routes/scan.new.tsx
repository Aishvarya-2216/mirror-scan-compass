import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { z } from "zod";

import { AppShell, PageHeading } from "@/components/mirror-ui";
import { ScanWorkbench } from "@/components/scan-workbench";

const searchSchema = z.object({ url: z.string().optional() });

export const Route = createFileRoute("/scan/new")({
  validateSearch: searchSchema,
  component: NewScanPage,
  head: () => ({
    meta: [
      { title: "New scan — MIRROR" },
      {
        name: "description",
        content:
          "Configure a MIRROR session. Run a reviewed demonstration fixture, or a live scan of an origin your operator has approved.",
      },
      { property: "og:title", content: "New scan — MIRROR" },
      {
        property: "og:description",
        content:
          "Configure a MIRROR session. Run a reviewed demonstration fixture, or a live scan of an origin your operator has approved.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
});

function NewScanPage() {
  const search = Route.useSearch();
  const navigate = useNavigate();

  return (
    <AppShell active="new-scan">
      <PageHeading
        eyebrow="SESSION CONFIGURATION"
        title="New scan"
        description="Every request below goes through a server function to the local scanner. Nothing in the browser ever talks to the backend directly."
      />
      <ScanWorkbench
        initialUrl={search.url}
        onCompleted={(runId) => void navigate({ to: "/results", search: { run: runId } })}
      />
    </AppShell>
  );
}
