import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { SafeMarkdown } from "../SafeMarkdown";

describe("SafeMarkdown security and entity capsule callbacks", () => {
  it("blocks javascript: and data: links while allowing https: with noopener noreferrer", () => {
    render(
      <SafeMarkdown text="[bad](javascript:alert(1)) [data](data:text/html,x) [good](https://example.com)" />
    );

    const good = screen.getByRole("link", { name: "good" });
    expect(good).toHaveAttribute("href", "https://example.com");
    expect(good).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(good).toHaveAttribute("rel", expect.stringContaining("noreferrer"));

    expect(screen.queryByRole("link", { name: "bad" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "data" })).not.toBeInTheDocument();
  });

  it("infers entity type and emits callback on #id clicks", () => {
    const onEntityClick = vi.fn();
    render(
      <SafeMarkdown
        text="检查计划 #101；然后查看市场合同 #202；最后确认制造所需的原材料物品 #34"
        onEntityClick={onEntityClick}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "#101" }));
    expect(onEntityClick).toHaveBeenCalledWith({ type: "plan", value: "101" });

    fireEvent.click(screen.getByRole("button", { name: "#202" }));
    expect(onEntityClick).toHaveBeenCalledWith({ type: "contract", value: "202" });

    fireEvent.click(screen.getByRole("button", { name: "#34" }));
    expect(onEntityClick).toHaveBeenCalledWith({ type: "item", value: "34" });
  });
});
