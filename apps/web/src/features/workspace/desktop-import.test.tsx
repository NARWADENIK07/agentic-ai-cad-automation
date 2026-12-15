import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../../components/ui/Toast";
import { ImportDocument } from "./Projects";
import { fileFromDesktop } from "./model";

const send = (detail: unknown): boolean => {
  const event = new CustomEvent("desktop:file-chosen", { detail, cancelable: true });
  act(() => {
    window.dispatchEvent(event);
  });
  return event.defaultPrevented;
};

describe("fileFromDesktop", () => {
  it("decodes the shell's openFileDialog result", () => {
    const file = fileFromDesktop({ name: "plate.FCStd", size: 3, data_base64: btoa("abc") });
    expect(file?.name).toBe("plate.FCStd");
    expect(file?.size).toBe(3);
  });
  it("refuses anything else", () => {
    for (const bad of [null, "x", {}, { name: "a" }, { name: "", data_base64: "AA==" }, { name: "a", data_base64: "%%%" }, { name: 5, data_base64: "AA==" }])
      expect(fileFromDesktop(bad)).toBeNull();
  });
});

describe("desktop:file-chosen", () => {
  it("opens the import dialog with the file and marks the event as taken", async () => {
    render(<ToastProvider><ImportDocument projectId="prj_1" onDone={vi.fn()} /></ToastProvider>);
    expect(send({ name: "my plate.FCStd", size: 3, data_base64: btoa("abc") })).toBe(true);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(screen.getByDisplayValue("my_plate")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Import" })).toBeEnabled();
  });
  it("ignores an invalid event and leaves it untaken", () => {
    render(<ToastProvider><ImportDocument projectId="prj_1" onDone={vi.fn()} /></ToastProvider>);
    expect(send({ name: "x" })).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
