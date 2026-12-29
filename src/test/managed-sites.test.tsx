import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ManagedSites } from "@/components/managed-sites";

const api = vi.hoisted(() => ({
  addSite: vi.fn(),
  listSites: vi.fn(),
  revokeSite: vi.fn(),
  inspectSite: vi.fn(),
  fetchDynamicStatus: vi.fn().mockResolvedValue({ ok: true, data: { enabled: true } }),
  listDynamicSites: vi.fn().mockResolvedValue({ ok: true, data: [] }),
  inspectDynamicSite: vi.fn(),
  registerDynamicSite: vi.fn(),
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
  fireEvent.click(screen.getByRole("button", { name: "Legacy approval" }));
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

it("waits for consent, reports live progress and aborts a cancelled inspection", async () => {
  api.listSites.mockResolvedValue({ ok: true, data: [] });
  api.listDynamicSites.mockResolvedValueOnce({
    ok: true,
    data: [
      {
        id: "b".repeat(32),
        canonical_url: "https://fixture.example/",
        permitted_mode: "public_passive",
        verification_status: "unverified",
      },
    ],
  });
  api.inspectDynamicSite.mockImplementationOnce(
    ({ signal }) =>
      new Promise((_resolve, reject) =>
        signal.addEventListener("abort", () => reject(signal.reason)),
      ),
  );
  render(<ManagedSites onDemo={vi.fn()} />);
  const inspect = await screen.findByRole("button", { name: /^Inspect$/ });
  expect(inspect).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/I have permission/));
  fireEvent.click(screen.getByText("Approved dependencies"));
  fireEvent.change(screen.getByLabelText("Dependency origins"), {
    target: { value: "https://assets.example\nhttps://fonts.example" },
  });
  expect(inspect).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/I approve these dependency origins/));
  fireEvent.click(inspect);
  await screen.findByText(/Waiting for browser evidence/);
  expect(api.inspectDynamicSite).toHaveBeenCalledWith({
    data: {
      id: "b".repeat(32),
      mobile: false,
      generate_tests: false,
      permission_confirmed: true,
      dependency_origins: ["https://assets.example", "https://fonts.example"],
      dependencies_confirmed: true,
    },
    signal: expect.any(AbortSignal),
  });
  fireEvent.click(screen.getByRole("button", { name: "Cancel inspection" }));
  await screen.findByText("Stopped waiting for the inspection.");
  expect(api.inspectDynamicSite.mock.calls[0]?.[0].signal.aborted).toBe(true);
  expect(screen.getByLabelText("Dependency origins")).toHaveValue("");
  expect(inspect).toBeDisabled();
});

it("registers and passively inspects a consented public URL without ownership or dependencies", async () => {
  const website = {
    id: "c".repeat(32),
    canonical_url: "https://public.example/catalog",
    verification_status: "unverified",
  };
  api.registerDynamicSite.mockResolvedValueOnce({ ok: true, data: website });
  api.inspectDynamicSite.mockResolvedValueOnce({
    ok: false,
    error: { message: "Fixture finished" },
  });
  render(<ManagedSites onDemo={vi.fn()} />);
  const quick = await screen.findByRole("button", { name: "Register and inspect" });
  fireEvent.change(screen.getByLabelText("Dynamic website URL"), {
    target: { value: website.canonical_url },
  });
  expect(quick).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/I have permission/));
  fireEvent.click(quick);
  await screen.findByText("Fixture finished");
  expect(api.registerDynamicSite).toHaveBeenCalledWith({
    data: { url: website.canonical_url, requested_mode: "public_passive" },
    signal: expect.any(AbortSignal),
  });
  expect(api.inspectDynamicSite).toHaveBeenLastCalledWith({
    data: {
      id: website.id,
      mobile: false,
      generate_tests: false,
      permission_confirmed: true,
    },
    signal: expect.any(AbortSignal),
  });
});

it("rescans only the prior passive registration with the individually selected origin", async () => {
  const site = {
    id: "d".repeat(32),
    canonical_url: "https://reviewed.example/",
    permitted_mode: "public_passive",
    verification_status: "unverified",
  };
  api.listDynamicSites.mockResolvedValueOnce({ ok: true, data: [site] });
  const report = {
    page: {
      url: site.canonical_url,
      title: "Fixture",
      status_code: 200,
      load_duration_ms: 10,
      javascript_errors: [],
      failed_requests: [],
    },
    graph: {
      nodes: [{ url: site.canonical_url, depth: 0, status_code: 200, state: "scanned" }],
      edges: [],
    },
    findings: [],
    blocked: [],
    limitations: [],
    requests_used: 1,
    response_bytes: 30,
    dependency_suggestions: [
      { origin: "https://selected.example", resource_types: ["script"] },
      { origin: "https://unselected.example", resource_types: ["stylesheet"] },
    ],
  };
  api.inspectDynamicSite.mockResolvedValueOnce({ ok: true, data: report }).mockResolvedValueOnce({
    ok: true,
    data: {
      ...report,
      dependency_suggestions: [{ origin: "https://redirect.example", resource_types: ["script"] }],
    },
  });
  render(<ManagedSites onDemo={vi.fn()} />);
  const inspect = await screen.findByRole("button", { name: /^Inspect$/ });
  fireEvent.click(screen.getByLabelText(/I have permission/));
  fireEvent.click(inspect);
  await screen.findByText("Origins observed in the last inspection");
  fireEvent.click(screen.getByText("Approved dependencies"));
  const add = screen.getAllByRole("button", { name: "Add for review" });
  const [selected] = add;
  if (!selected) throw new Error("The proposed origin was not shown");
  fireEvent.click(selected);
  expect(api.inspectDynamicSite).toHaveBeenLastCalledWith({
    data: expect.not.objectContaining({ dependency_origins: expect.anything() }),
    signal: expect.any(AbortSignal),
  });
  fireEvent.click(screen.getByRole("button", { name: "Approve selected origins and rescan" }));
  await screen.findByText(/https:\/\/redirect.example/);
  expect(screen.getByLabelText("Dependency origins")).toHaveValue("https://selected.example");
  expect(screen.getByLabelText(/I approve these dependency origins/)).not.toBeChecked();
  expect(api.inspectDynamicSite).toHaveBeenLastCalledWith({
    data: expect.objectContaining({
      id: site.id,
      permission_confirmed: true,
      staging_confirmed: false,
      dependencies_confirmed: true,
      dependency_origins: ["https://selected.example"],
    }),
    signal: expect.any(AbortSignal),
  });
});

it("requires browser session consent and keeps authenticated scans off unverified sites", async () => {
  const id = "e".repeat(32);
  api.listSites.mockResolvedValue({ ok: true, data: [] });
  api.listDynamicSites.mockResolvedValueOnce({
    ok: true,
    data: [{ id, canonical_url: "https://fixture.example/", permitted_mode: "public_passive", verification_status: "unverified" }],
  });
  api.inspectDynamicSite.mockResolvedValueOnce({ ok: false, error: { message: "Fixture ended" } });
  render(<ManagedSites onDemo={vi.fn()} />);

  const inspect = await screen.findByRole("button", { name: /^Inspect$/ });
  fireEvent.click(screen.getByLabelText(/I have permission/));
  fireEvent.click(screen.getByText("Scan mode and crawl limits"));
  const mode = screen.getByLabelText("Browser mode");
  fireEvent.change(mode, { target: { value: "authenticated" } });
  fireEvent.click(screen.getByLabelText(/operator-provisioned disposable test session/));
  expect(inspect).toBeDisabled();

  fireEvent.change(mode, { target: { value: "real_browser" } });
  expect(inspect).toBeDisabled();
  fireEvent.click(screen.getByLabelText(/Authorize first-party session cookies/));
  fireEvent.click(inspect);
  await screen.findByText("Fixture ended");
  expect(api.inspectDynamicSite).toHaveBeenLastCalledWith({
    data: {
      id, mobile: false, generate_tests: false, permission_confirmed: true,
      browser_mode: "real_browser", browser_session_confirmed: true, continuation_pages: 2,
    },
    signal: expect.any(AbortSignal),
  });
});
it("keeps Add website enabled while the registry refresh is still pending", async () => {
  // The legacy panel's initial listSites refresh never settles.  The form must
  // not depend on it: the Add website button stays disabled only while the
  // origin is empty, never because a background read is pending.
  api.listSites.mockReset();
  api.listSites.mockImplementationOnce(
    ({ signal }: { signal: AbortSignal }) =>
      new Promise((_resolve, reject) => signal.addEventListener("abort", () => reject(signal.reason))),
  );
  const site = {
    origin: "https://project.example",
    owner: "owner",
    id: "f".repeat(32),
    status: "pending",
  };
  api.addSite.mockResolvedValueOnce({ ok: true, data: [site] });

  render(<ManagedSites onDemo={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Legacy approval" }));
  const add = screen.getByRole("button", { name: "Add website" });
  expect(add).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Website origin"), { target: { value: site.origin } });
  // The refresh is still pending, yet the form is usable.
  expect(add).toBeEnabled();
  expect(screen.getByLabelText("Website origin")).toBeEnabled();
  fireEvent.click(add);
  await screen.findByText("pending");
  // The user action superseded the pending background read and reached the API.
  expect(api.listSites.mock.calls[0]?.[0].signal.aborted).toBe(true);
  expect(api.addSite).toHaveBeenCalledWith({
    data: { origin: site.origin },
    signal: expect.any(AbortSignal),
  });
});

it("does not leave the legacy form disabled after a cancelled request", async () => {
  api.listSites.mockReset();
  api.listSites.mockResolvedValue({ ok: true, data: [] });
  api.addSite.mockImplementationOnce(
    ({ signal }: { signal: AbortSignal }) =>
      new Promise((_resolve, reject) =>
        signal.addEventListener("abort", () => reject(signal.reason)),
      ),
  );

  render(<ManagedSites onDemo={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Legacy approval" }));
  await screen.findByText(/No websites registered/);
  fireEvent.change(screen.getByLabelText("Website origin"), {
    target: { value: "https://project.example" },
  });
  const add = screen.getByRole("button", { name: "Add website" });
  fireEvent.click(add);
  await screen.findByRole("button", { name: "Cancel request" });
  expect(add).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Cancel request" }));
  await screen.findByText(/Stopped waiting/);
  // The cancelled add releases the form so a retry is possible.
  expect(add).toBeEnabled();
  expect(screen.getByLabelText("Website origin")).toBeEnabled();
});
