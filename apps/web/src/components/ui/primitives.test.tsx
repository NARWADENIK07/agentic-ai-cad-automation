import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Button, Card, Chip, ChipButton, Dialog, IconButton, Menu, ResizeHandle, Skeleton, Tabs, TextArea, ToastProvider, Tooltip, useToast } from ".";

describe("Button and IconButton", () => {
  it("is a real button, defaults to type=button and activates with Enter and Space", async () => {
    const onClick = vi.fn();
    const user = userEvent.setup();
    render(<Button onClick={onClick}>Approve and run</Button>);
    const b = screen.getByRole("button", { name: "Approve and run" });
    expect(b).toHaveAttribute("type", "button");
    await user.tab();
    expect(b).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(onClick).toHaveBeenCalledTimes(2);
  });

  it("a disabled button cannot be clicked or focused", async () => {
    const onClick = vi.fn();
    const user = userEvent.setup();
    render(<Button disabled onClick={onClick}>Approve and run</Button>);
    await user.click(screen.getByRole("button"));
    await user.tab();
    expect(onClick).not.toHaveBeenCalled();
    expect(screen.getByRole("button")).not.toHaveFocus();
  });

  it("an icon button is named by aria-label", () => {
    render(<IconButton aria-label="Close preview">x</IconButton>);
    expect(screen.getByRole("button", { name: "Close preview" })).toBeInTheDocument();
  });
});

describe("TextArea", () => {
  it("Enter submits, Shift+Enter does not", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<TextArea aria-label="Message" onSubmit={onSubmit} />);
    await user.click(screen.getByLabelText("Message"));
    await user.keyboard("a{Shift>}{Enter}{/Shift}b");
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByLabelText("Message")).toHaveValue("a\nb");
    await user.keyboard("{Enter}");
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("does not submit while an IME composition is active", () => {
    const onSubmit = vi.fn();
    render(<TextArea aria-label="Message" onSubmit={onSubmit} />);
    const el = screen.getByLabelText("Message");
    const ev = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, isComposing: true });
    el.dispatchEvent(ev);
    expect(onSubmit).not.toHaveBeenCalled();
  });
});

describe("Chip and Card and Skeleton", () => {
  it("a chip button is keyboard operable, a plain chip is not a button", async () => {
    const onClick = vi.fn();
    const user = userEvent.setup();
    render(
      <>
        <Chip tone="warning">Assumed</Chip>
        <ChipButton onClick={onClick}>Create a mounting plate</ChipButton>
      </>,
    );
    expect(screen.getAllByRole("button")).toHaveLength(1);
    await user.tab();
    await user.keyboard("{Enter}");
    expect(onClick).toHaveBeenCalled();
  });

  it("card renders children and skeleton is hidden from assistive tech", () => {
    const { container } = render(
      <Card>
        <Skeleton />
        Body
      </Card>,
    );
    expect(screen.getByText("Body")).toBeInTheDocument();
    expect(container.querySelector(".ui-skeleton")).toHaveAttribute("aria-hidden", "true");
  });
});

function DialogHarness({ onClose = () => {} }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button onClick={() => setOpen(true)}>Open</Button>
      <Dialog
        open={open}
        onClose={() => {
          onClose();
          setOpen(false);
        }}
        title="Delete document"
        description="This cannot be undone."
        actions={
          <>
            <Button onClick={() => setOpen(false)}>Cancel</Button>
            <Button variant="danger">Delete</Button>
          </>
        }
      />
    </>
  );
}

describe("Dialog", () => {
  it("has dialog semantics, traps focus, closes on Esc and returns focus", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(<DialogHarness onClose={onClose} />);
    const opener = screen.getByRole("button", { name: "Open" });
    await user.click(opener);
    const dlg = screen.getByRole("dialog", { name: "Delete document" });
    expect(dlg).toHaveAttribute("aria-modal", "true");
    expect(dlg).toHaveAccessibleDescription("This cannot be undone.");
    const cancel = within(dlg).getByRole("button", { name: "Cancel" });
    const del = within(dlg).getByRole("button", { name: "Delete" });
    expect(cancel).toHaveFocus();
    await user.tab();
    expect(del).toHaveFocus();
    await user.tab();
    expect(cancel).toHaveFocus(); // wrapped, never reaches the page behind
    await user.tab({ shift: true });
    expect(del).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(opener).toHaveFocus();
  });
});

describe("Menu", () => {
  const setup = () => {
    const picked = vi.fn();
    const user = userEvent.setup();
    render(
      <Menu
        label="Attach"
        trigger="+"
        items={[
          { id: "a", label: "Drawing", onSelect: () => picked("a") },
          { id: "b", label: "STEP file", disabled: true, onSelect: () => picked("b") },
          { id: "c", label: "Document", onSelect: () => picked("c") },
        ]}
      />,
    );
    return { picked, user, trigger: screen.getByRole("button", { name: "Attach" }) };
  };

  it("opens with Enter, moves with arrows skipping disabled items, selects with Enter", async () => {
    const { picked, user, trigger } = setup();
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    trigger.focus();
    await user.keyboard("{Enter}");
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("menuitem", { name: "Drawing" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Document" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Drawing" })).toHaveFocus();
    await user.keyboard("{ArrowUp}{Enter}");
    expect(picked).toHaveBeenCalledWith("c");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("Esc closes and refocuses the trigger; a disabled item does nothing", async () => {
    const { picked, user, trigger } = setup();
    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: "STEP file" }));
    expect(picked).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});

describe("Tooltip", () => {
  it("shows on focus, describes the control and hides on Esc", async () => {
    const user = userEvent.setup();
    render(
      <Tooltip text="Toggle sidebar">
        <IconButton aria-label="Sidebar">s</IconButton>
      </Tooltip>,
    );
    const b = screen.getByRole("button", { name: "Sidebar" });
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument(); // hidden elements are not in the a11y tree
    await user.tab();
    expect(screen.getByRole("tooltip")).toHaveTextContent("Toggle sidebar");
    expect(b).toHaveAccessibleDescription("Toggle sidebar");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  });
});

describe("Toast", () => {
  it("announces in a polite live region and disappears after 4 s", () => {
    vi.useFakeTimers();
    try {
      const Trigger = () => {
        const t = useToast();
        return <button onClick={() => t.show("Approved")}>go</button>;
      };
      render(
        <ToastProvider>
          <Trigger />
        </ToastProvider>,
      );
      act(() => screen.getByText("go").click());
      const region = screen.getByRole("status");
      expect(region).toHaveAttribute("aria-live", "polite");
      expect(within(region).getByText("Approved")).toBeInTheDocument();
      act(() => void vi.advanceTimersByTime(3900));
      expect(screen.getByText("Approved")).toBeInTheDocument();
      act(() => void vi.advanceTimersByTime(200));
      expect(screen.queryByText("Approved")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("Tabs", () => {
  it("roving tabindex, arrow keys wrap, Home/End, panel wiring", async () => {
    const user = userEvent.setup();
    render(
      <Tabs
        label="Artifact"
        tabs={[
          { id: "preview", label: "Preview", content: "P" },
          { id: "tree", label: "Feature tree", content: "T" },
          { id: "checks", label: "Checks", content: "C" },
        ]}
      />,
    );
    const tabs = screen.getAllByRole("tab");
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[1]).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("tabpanel")).toHaveAccessibleName("Preview");
    await user.tab();
    expect(tabs[0]).toHaveFocus();
    await user.keyboard("{ArrowRight}");
    expect(tabs[1]).toHaveFocus();
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tabpanel")).toHaveTextContent("T");
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(tabs[0]).toHaveFocus(); // wrapped
    await user.keyboard("{ArrowLeft}");
    expect(tabs[2]).toHaveFocus();
    await user.keyboard("{Home}");
    expect(tabs[0]).toHaveFocus();
    await user.keyboard("{End}");
    expect(tabs[2]).toHaveFocus();
  });
});

describe("ResizeHandle", () => {
  it("is a focusable separator exposing its value; arrows and Home/End respect the limits", async () => {
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<ResizeHandle label="Resize preview" value={400} min={380} max={500} invert onChange={onChange} />);
    const h = screen.getByRole("separator", { name: "Resize preview" });
    expect(h).toHaveAttribute("aria-valuenow", "400");
    expect(h).toHaveAttribute("aria-valuemin", "380");
    await user.tab();
    expect(h).toHaveFocus();
    await user.keyboard("{ArrowLeft}"); // invert: left grows
    expect(onChange).toHaveBeenLastCalledWith(416);
    await user.keyboard("{ArrowRight}");
    expect(onChange).toHaveBeenLastCalledWith(384);
    await user.keyboard("{Home}");
    expect(onChange).toHaveBeenLastCalledWith(380);
    await user.keyboard("{End}");
    expect(onChange).toHaveBeenLastCalledWith(500);
  });
});
