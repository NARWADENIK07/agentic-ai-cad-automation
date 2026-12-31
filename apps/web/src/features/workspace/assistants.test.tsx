import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { useAuth } from "../../stores/auth";
import { PlanCard } from "../chat/PlanCard";
import { Assistants } from "./Assistants";

const row = { id: "ast_1", name: "Claude", organization_id: "org_1", status: "active", created_at: "2026-12-26T10:00:00Z", expires_at: "2027-03-26T10:00:00Z", revoked_at: null, last_used_at: null };
const hoisted = vi.hoisted(() => ({ calls: [] as unknown[][], rows: [] as unknown[] }));
vi.mock("../../services/admin-api", () => ({
  adminApi: {
    assistantTokens: async () => hoisted.rows,
    createAssistantToken: async (...a: unknown[]) => { hoisted.calls.push(["create", ...a]); hoisted.rows = [row]; return { ...row, token: "cas_once" }; },
    revokeAssistantToken: async (id: string) => { hoisted.calls.push(["revoke", id]); hoisted.rows = [{ ...row, status: "revoked" }]; },
  },
}));

const profile = (mode: "required" | "local", organizations = [{ id: "org_1", role: "owner" }]) => ({ id: "u", email: "a@example.com", display_name: "A", mode, organizations });
const show = () => render(<ToastProvider><Assistants /></ToastProvider>);

describe("assistant tokens", () => {
  beforeEach(() => { hoisted.calls = []; hoisted.rows = []; useAuth.setState({ profile: profile("required") }); });

  it("shows a new token until Done, then never again, and revokes", async () => {
    show();
    expect(await screen.findByText("No assistant has access.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name of the assistant"), " Claude ");
    await userEvent.click(screen.getByRole("button", { name: "Create token" }));
    expect(await screen.findByText("cas_once")).toBeInTheDocument();
    expect(hoisted.calls[0]).toEqual(["create", "Claude", undefined]);
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText("cas_once")).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Revoke Claude" }));
    expect(await within(screen.getByRole("table")).findByText("Revoked")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Revoke Claude" })).not.toBeInTheDocument();
  });

  it("asks for the organization only when there are several", async () => {
    useAuth.setState({ profile: profile("required", [{ id: "org_1", role: "owner" }, { id: "org_2", role: "engineer" }]) });
    show();
    await userEvent.type(await screen.findByLabelText("Name of the assistant"), "x");
    await userEvent.selectOptions(screen.getByLabelText("For the projects"), "org_2");
    await userEvent.click(screen.getByRole("button", { name: "Create token" }));
    await screen.findByText("cas_once");
    expect(hoisted.calls[0]).toEqual(["create", "x", "org_2"]);
  });

  // Evidence: test_every_action_against_an_assistant_of_an_owner and test_expired_revoked_unknown_and_foreign, tests/security/test_assistant_tokens.py.
  it("what a token may not do, who can use it and its state are readable without a click", async () => {
    hoisted.rows = [row, { ...row, id: "ast_2", name: "Old", status: "expired" }];
    show();
    expect(await screen.findByText("Expired")).toBeVisible();
    expect(screen.getByText("Active")).toBeVisible();
    expect(screen.getByText(/Its token cannot approve/)).toBeVisible();
    expect(screen.getByText(/Anyone who has a token can use it until it expires or you revoke it\./)).toBeVisible();
  });

  it("a new token and that it is shown only once are readable without a click", async () => {
    show();
    await userEvent.type(await screen.findByLabelText("Name of the assistant"), "Claude");
    await userEvent.click(screen.getByRole("button", { name: "Create token" }));
    expect(await screen.findByText("cas_once")).toBeVisible();
    expect(screen.getByText(/it is shown only once/)).toBeVisible();
  });

  it("offers no token in local mode", () => {
    useAuth.setState({ profile: profile("local") });
    show();
    expect(screen.getByText(/local mode/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create token" })).not.toBeInTheDocument();
  });
});

describe("plan card", () => {
  const plan = { summary: "s", document_name: "d", risk: "low", parameters: [], steps: [], assumptions: [], limitations: [], expected_outputs: [] };
  const card = (proposedBy: string | null) =>
    render(<PlanCard item={{ id: "p", kind: "plan", requestId: "r", proposedBy, approval: { plan, plan_hash: "h", policy: null } as never, decision: "pending" }} onApprove={vi.fn()} onReject={vi.fn()} onEdit={vi.fn()} />);
  it("names the assistant, and nobody when a person asked", () => {
    const { unmount } = card("Claude");
    expect(screen.getByText("Proposed by assistant: Claude")).toBeInTheDocument();
    unmount();
    card(null);
    expect(screen.queryByTestId("proposed-by")).not.toBeInTheDocument();
  });
});
