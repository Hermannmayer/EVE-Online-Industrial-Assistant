import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { RhineSearchField } from "../RhineControls";
import { RhineDialog } from "../RhineDialog";
import { RhineSelect } from "../RhineSelect";
import { RhineTabs } from "../RhineTabs";

describe("RhineSearchField debounce behavior", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("does not fire onSubmit on initial mount and submits immediately on Enter", () => {
    const onChange = vi.fn();
    const onSubmit = vi.fn();
    render(<RhineSearchField value="trit" onChange={onChange} onSubmit={onSubmit} placeholder="search" />);

    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(onSubmit).not.toHaveBeenCalled();

    const input = screen.getByPlaceholderText("search");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});

describe("RhineDialog core behavior", () => {
  it("renders title, error alert slot, closes via close button, and respects defaultReject focus", () => {
    const onOpenChange = vi.fn();
    render(
      <RhineDialog
        open
        onOpenChange={onOpenChange}
        title="Delete Plan"
        subtitle="Confirm action"
        error="Operation failed"
        defaultReject
        footer={
          <>
            <button type="button" data-rhine-cancel="">
              Cancel
            </button>
            <button type="button">Confirm</button>
          </>
        }
      >
        <div>Body Content</div>
      </RhineDialog>
    );

    expect(screen.getByText("Delete Plan")).toBeInTheDocument();
    expect(screen.getByText("Confirm action")).toBeInTheDocument();
    expect(screen.getByText("Body Content")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Operation failed");
    expect(screen.getByText("Cancel")).toHaveFocus();

    const closeBtn = document.querySelector("[data-rhine-dialog-close]") as HTMLButtonElement | null;
    expect(closeBtn).not.toBeNull();
    fireEvent.click(closeBtn!);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});

describe("RhineSelect core interaction", () => {
  it("opens listbox, selects enabled option, skips disabled option, and closes on Escape", () => {
    const onChange = vi.fn();
    render(
      <RhineSelect
        value="jita"
        onChange={onChange}
        ariaLabel="Hub"
        options={[
          { value: "jita", label: "Jita" },
          { value: "amarr", label: "Amarr" },
          { value: "dodixie", label: "Dodixie", disabled: true },
        ]}
      />
    );

    const trigger = screen.getByRole("combobox", { name: "Hub" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(trigger).toHaveTextContent("Jita");

    fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");

    const disabledOpt = screen.getByRole("option", { name: "Dodixie" });
    expect(disabledOpt).toBeDisabled();
    fireEvent.click(disabledOpt);
    expect(onChange).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("option", { name: "Amarr" }));
    expect(onChange).toHaveBeenCalledWith("amarr");
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(trigger);
    expect(screen.getByRole("listbox")).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it("supports keyboard ArrowDown/ArrowUp/Enter navigation, option groups, and stopPropagation", () => {
    const onChange = vi.fn();
    const onParentClick = vi.fn();
    render(
      <div onClick={onParentClick}>
        <RhineSelect
          value="a"
          onChange={onChange}
          ariaLabel="Grouped"
          stopPropagation
          options={[
            { value: "a", label: "Alpha", group: "Group 1" },
            { value: "b", label: "Beta", group: "Group 1", disabled: true },
            { value: "c", label: "Gamma", group: "Group 2" },
          ]}
        />
      </div>
    );

    const trigger = screen.getByRole("combobox", { name: "Grouped" });
    fireEvent.click(trigger);
    expect(onParentClick).not.toHaveBeenCalled();
    expect(screen.getByText("Group 1")).toBeInTheDocument();
    expect(screen.getByText("Group 2")).toBeInTheDocument();

    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    fireEvent.keyDown(trigger, { key: "Enter" });
    expect(onChange).toHaveBeenCalledWith("c");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });
});

describe("RhineTabs interaction", () => {
  it("renders full-width page and segmented variants, switches on click and arrow keys, skips disabled", () => {
    const onChange = vi.fn();
    const items = [
      { key: "one", label: "One" },
      { key: "two", label: "Two", disabled: true },
      { key: "three", label: "Three" },
    ] as const;

    const { rerender } = render(
      <RhineTabs variant="page" ariaLabel="Main Tabs" value="one" onChange={onChange} items={items} />
    );
    const tablist = screen.getByRole("tablist", { name: "Main Tabs" });
    expect(tablist).toHaveAttribute("aria-orientation", "horizontal");
    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(screen.getByRole("tab", { name: "One" })).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(screen.getByRole("tab", { name: "One" }), { key: "ArrowRight" });
    expect(onChange).toHaveBeenCalledWith("three");

    rerender(
      <RhineTabs variant="segmented" ariaLabel="Sub Tabs" value="one" onChange={onChange} items={items} />
    );
    expect(screen.getByRole("tablist", { name: "Sub Tabs" })).toHaveAttribute("aria-orientation", "horizontal");
    expect(screen.getByRole("tab", { name: "Two" })).toBeDisabled();
    fireEvent.click(screen.getByRole("tab", { name: "One" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("tab", { name: "Two" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("tab", { name: "Three" }));
    expect(onChange).toHaveBeenCalledTimes(2);
  });
});
