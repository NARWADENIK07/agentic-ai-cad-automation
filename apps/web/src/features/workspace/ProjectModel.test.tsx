import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ApiError } from "../../services/api";
import { adminApi, type ModelSettings, type Role } from "../../services/admin-api";
import { useProjects } from "../../stores/projects";
import { can, formatUsd } from "./model";
import { ProjectModel } from "./ProjectModel";

const PRICE = { input_usd_per_mtok: 2, output_usd_per_mtok: 10, as_of: "2026-12-26" };
const settings = (extra: Partial<ModelSettings> = {}): ModelSettings => ({
  policy: { allow_external: false, provider: null, max_output_tokens: null, daily_budget_usd: null },
  effective: { provider: "local", model: "local-1", is_local: true },
  server_default: { provider: "local", model: "local-1", is_local: true },
  external_allowed_by_server: true,
  choices: [
    { name: "local", model: "local-1", is_local: true, configured: true, selectable: true, max_output_tokens: null, price: null },
    { name: "cloud", model: "cloud-1", is_local: false, configured: false, selectable: true, max_output_tokens: 1000, price: PRICE },
  ],
  spent_today_usd: 0, updated_by: null, updated_at: null, ...extra,
});
const show = (role: Role) => {
  useProjects.setState({ items: [{ id: "p1", name: "Plates", description: "", created_at: "", role }], currentId: "p1", loaded: true });
  render(<ToastProvider><ProjectModel /></ToastProvider>);
};

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(adminApi, "modelSettings").mockResolvedValue(settings());
  vi.spyOn(adminApi, "usage").mockResolvedValue({ from: "", to: "", items: [], total: { calls: 0, failed_calls: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0 } });
});

describe("ProjectModel", () => {
  it("asks for consent and a budget before a cloud model can be saved", async () => {
    const save = vi.spyOn(adminApi, "saveModelSettings").mockResolvedValue(
      settings({ policy: { allow_external: true, provider: "cloud", max_output_tokens: null, daily_budget_usd: 2 }, effective: { provider: "cloud", model: "cloud-1", is_local: false }, spent_today_usd: 0.5 }),
    );
    show("owner");
    const user = userEvent.setup();
    const button = await screen.findByRole("button", { name: "Save model" });
    await user.selectOptions(screen.getByLabelText("Model"), "cloud");
    expect(button).toBeDisabled();
    expect(screen.getByText(/no API key for this model/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Daily budget/), "2");
    expect(button).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(button);
    expect(save).toHaveBeenCalledWith("p1", { provider: "cloud", allow_external: true, daily_budget_usd: 2, max_output_tokens: null });
    expect(await screen.findByText("Cloud model", { selector: ".ui-chip" })).toBeInTheDocument();
    expect(screen.getByTestId("spent")).toHaveTextContent("$0.5000 of $2.00");
  });

  it("choosing another model takes the consent back", async () => {
    show("admin");
    const user = userEvent.setup();
    const model = await screen.findByLabelText("Model");
    await user.selectOptions(model, "cloud");
    await user.click(screen.getByRole("checkbox"));
    await user.selectOptions(model, "local");
    await user.selectOptions(model, "cloud");
    expect(screen.getByRole("checkbox")).not.toBeChecked();
  });

  it("offers no cloud model while the server forbids them", async () => {
    vi.spyOn(adminApi, "modelSettings").mockResolvedValue(settings({ external_allowed_by_server: false }));
    show("owner");
    expect(await screen.findByRole("option", { name: "cloud-1 (cloud)" })).toBeDisabled();
    expect(screen.getByText(/switched off on this server/)).toBeInTheDocument();
  });

  it("a model that the server no longer offers, and the money used, are readable without a click", async () => {
    vi.spyOn(adminApi, "modelSettings").mockResolvedValue(settings({ effective: null, policy: { allow_external: true, provider: "gone", max_output_tokens: null, daily_budget_usd: 2 }, spent_today_usd: 0.5 }));
    show("owner");
    expect(await screen.findByText(/no longer offered by the server\. Choose another one\./)).toBeVisible();
    expect(screen.getByText(/Used today: \$0\.5000 of \$2\.00/)).toBeVisible();
  });

  it("gives no consent to a server default that is a cloud model", async () => {
    vi.spyOn(adminApi, "modelSettings").mockResolvedValue(settings({ server_default: { provider: "cloud", model: "cloud-1", is_local: false } }));
    show("owner");
    expect(await screen.findByText(/until you choose a model here by name/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("shows the refusal of the server", async () => {
    vi.spyOn(adminApi, "saveModelSettings").mockRejectedValue(new ApiError(422, "INVALID_PARAMETERS", "Not offered."));
    show("owner");
    await userEvent.click(await screen.findByRole("button", { name: "Save model" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not offered.");
  });

  it("a reviewer sees usage only, engineer and viewer nothing", async () => {
    show("reviewer");
    expect(await screen.findByText(/No model has been called/)).toBeInTheDocument();
    expect(screen.queryByRole("form")).toBeNull();
    for (const role of ["engineer", "viewer"] as const) expect(can(role, "manage_models") || can(role, "read_usage")).toBe(false);
    expect(can("reviewer", "read_usage") && can("admin", "read_usage")).toBe(true);
  });

  it("never shows a small cost as zero", () => {
    expect([formatUsd(0), formatUsd(0.00001), formatUsd(0.0012), formatUsd(3)]).toEqual(["$0.00", "under $0.0001", "$0.0012", "$3.00"]);
  });
});
