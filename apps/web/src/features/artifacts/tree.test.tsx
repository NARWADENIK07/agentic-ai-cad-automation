import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Report } from "../../services/chat-api";
import type { Shown } from "../../stores/artifacts";
import { TreeTab } from "./Tabs";

describe("feature tree (F38)", () => {
  it("shows a feature type it does not know as text", () => {
    const features = [{ id: "case", type: "shell", state: "valid", upstream: ["corners"], parameters: { direction: "inward" } }];
    const shown = { projectId: "proj_1", requestId: "req_1", documentName: "enclosure", plan: null, artifacts: [], report: { inspection: { features } } as unknown as Report } as Shown;
    render(<TreeTab shown={shown} />);
    const row = within(screen.getByTestId("feature-tree")).getByRole("listitem");
    expect(within(row).getByText("Shell")).toBeVisible();
    expect(screen.getByText("case, builds on corners")).toBeInTheDocument();
    expect(row).toHaveTextContent("Valid");
  });
});
