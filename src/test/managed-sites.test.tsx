import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ManagedSites } from "@/components/managed-sites";

const api = vi.hoisted(() => ({
  addSite: vi.fn(),
  listSites: vi.fn(),
  revokeSite: vi.fn(),
  inspectSite: vi.fn(),
}));
vi.mock("@/lib/mirror-api", () => api);

it("requires approval, sends only a selected ID and clears evidence on revoke", async () => {
  const site = {
    origin: "https://project.example",
    owner: "owner",
    id: "a".repeat(32),
    status: "pending",
  };
  api.listSites
    .mockResolvedValueOnce({ ok: true, data: [] })
    .mockResolvedValue({ ok: true, data: [{ ...site, status: "approved" }] });
  api.addSite.mockResolvedValue({ ok: true, data: [site] });
  api.revokeSite.mockResolvedValue({ ok: true, data: [] });
  api.inspectSite.mockResolvedValue({
    ok: true,
    data: {
      page: {
        title: "Fixture",
        url: site.origin,
        status_code: 200,
        load_duration_ms: 50,
        javascript_errors: [],
      },
      graph: {
        nodes: [{ url: site.origin, depth: 0, state: "scanned", status_code: 200 }],
        edges: [],
      },
      blocked: ["WebSocket blocked"],
      limitations: ["Incomplete rendering"],
      findings: [],
      requests_used: 1,
      response_bytes: 18,
    },
  });
  render(<ManagedSites onDemo={vi.fn()} />);
  await screen.findByText(/No websites registered/);
  fireEvent.change(screen.getByLabelText("Website origin"), { target: { value: site.origin } });
  fireEvent.click(screen.getByText("Add website"));
  await screen.findByText("pending");
  const inspect = screen.getByText("Inspect homepage");
  expect(inspect).toBeDisabled();
  expect(api.inspectSite).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Refresh"));
  await screen.findByText("approved");
  fireEvent.click(screen.getByRole("radio"));
  fireEvent.click(screen.getByLabelText(/Mobile viewport/));
  fireEvent.click(inspect);
  await screen.findByText("Incomplete rendering");
  expect(api.inspectSite).toHaveBeenCalledWith({
    data: { id: site.id, mobile: true, generate_tests: false },
    signal: expect.any(AbortSignal),
  });
  fireEvent.click(screen.getByText("Revoke approval"));
  await waitFor(() => expect(screen.queryByText("Incomplete rendering")).toBeNull());
  expect(api.revokeSite).toHaveBeenCalledWith({
    data: { id: site.id },
    signal: expect.any(AbortSignal),
  });
  expect(inspect).toBeDisabled();
});
