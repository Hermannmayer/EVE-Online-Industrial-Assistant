/**
 * MessageItem 与 Composer 回归测试：零耗时不渲染孤立"0"、报错保留部分正文、外部焦点粘贴图片不拦截。
 */

import React, { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MessageItem } from "../MessageItem";
import { Composer } from "../Composer";

describe("MessageItem", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("toolStep.duration_ms === 0 时不渲染孤立的 '0' 文本", () => {
    render(
      <MessageItem
        msg={{
          role: "assistant",
          content: "完成",
          toolSteps: [{ name: "market.query", status: "done", duration_ms: 0 }],
        }}
        isUser={false}
        isLast={true}
        isPending={false}
        prevUser={null}
        running={false}
        sendPrompt={vi.fn()}
        pushToast={vi.fn()}
        setNav={vi.fn()}
      />
    );

    expect(screen.getByText("market.query")).toBeInTheDocument();
    expect(screen.queryByText(/0ms/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^0$/)).not.toBeInTheDocument();
  });

  it("流式报错时若已输出部分正文仍予以保留，并渲染错误卡片", () => {
    render(
      <MessageItem
        msg={{
          role: "assistant",
          content: "已生成的部分结论",
          failed: true,
          errorInfo: { code: "503", message: "上游超时", hint: "请稍后重试" },
        }}
        isUser={false}
        isLast={true}
        isPending={false}
        prevUser={{ role: "user", content: "分析" }}
        running={false}
        sendPrompt={vi.fn()}
        pushToast={vi.fn()}
        setNav={vi.fn()}
      />
    );

    expect(screen.getByText("common.ai.message.requestFailedCode")).toBeInTheDocument();
    expect(screen.getByText("上游超时")).toBeInTheDocument();
    expect(screen.getByText("已生成的部分结论")).toBeInTheDocument();
  });
});

describe("Composer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("焦点在 [data-ai-chat-root] 之外粘贴图片时不调用 preventDefault", () => {
    const setPastedImage = vi.fn();
    render(
      <div>
        <input data-testid="outside-input" />
        <div data-ai-chat-root="true">
          <Composer
            pastedImage={null}
            setPastedImage={setPastedImage}
            fileInputRef={createRef<HTMLInputElement>()}
            handlePickImage={vi.fn()}
            supportsImage={true}
            running={false}
            input=""
            setInput={vi.fn()}
            handlePaste={vi.fn()}
            sendPrompt={vi.fn()}
            stopStream={vi.fn()}
            contextRatio={0}
            contextCompacted={false}
          />
        </div>
      </div>
    );

    const outside = screen.getByTestId("outside-input");
    outside.focus();

    const file = new File([new Uint8Array([1, 2, 3])], "clip.png", { type: "image/png" });
    const pasteEvent = new Event("paste", { bubbles: true, cancelable: true }) as ClipboardEvent;
    Object.defineProperty(pasteEvent, "clipboardData", {
      value: {
        items: [{ kind: "file", type: "image/png", getAsFile: () => file }],
        files: [file],
      },
    });

    window.dispatchEvent(pasteEvent);
    expect(pasteEvent.defaultPrevented).toBe(false);
    expect(setPastedImage).not.toHaveBeenCalled();
  });
});
