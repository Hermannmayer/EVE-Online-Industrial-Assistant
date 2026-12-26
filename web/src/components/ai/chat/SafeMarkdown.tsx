/** 轻量安全 Markdown 渲染（零 dangerouslySetInnerHTML，杜绝 XSS 与布局递归） */
import React from "react";

export const SafeMarkdown: React.FC<{ text: string }> = ({ text }) => {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: React.ReactNode[] = [];
  let inCode = false;
  let codeLines: string[] = [];

  const renderInline = (line: string, keyPrefix: string) => {
    const parts = line.split(/(`[^`]+`|\*\*[^*]+\*\*|__[^_]+__)/g);
    return parts.map((part, idx) => {
      if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
        return (
          <code
            key={`${keyPrefix}-c-${idx}`}
            className="px-1 py-0.2 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] font-mono"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (
        ((part.startsWith("**") && part.endsWith("**")) || (part.startsWith("__") && part.endsWith("__"))) &&
        part.length >= 4
      ) {
        return (
          <strong key={`${keyPrefix}-b-${idx}`} className="font-semibold text-[var(--text-bright)]">
            {part.slice(2, -2)}
          </strong>
        );
      }
      return <React.Fragment key={`${keyPrefix}-t-${idx}`}>{part}</React.Fragment>;
    });
  };

  lines.forEach((line, i) => {
    if (line.trim().startsWith("```")) {
      if (!inCode) {
        inCode = true;
        codeLines = [];
      } else {
        inCode = false;
        blocks.push(
          <pre
            key={`code-${i}`}
            className="my-1 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-x-auto font-mono text-[var(--text-primary)] selectable"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {codeLines.join("\n")}
          </pre>
        );
      }
      return;
    }
    if (inCode) {
      codeLines.push(line);
      return;
    }
    if (/^[-*_]{3,}$/.test(line.trim())) {
      blocks.push(<hr key={`hr-${i}`} className="my-1.5 border-[var(--border)]" />);
    } else if (line.startsWith("### ")) {
      blocks.push(
        <div
          key={`h3-${i}`}
          className="font-semibold text-[var(--primary)] mt-1.5 mb-0.5"
          style={{ fontSize: "var(--fs-base)" }}
        >
          {renderInline(line.slice(4), `h3-${i}`)}
        </div>
      );
    } else if (line.startsWith("## ") || line.startsWith("# ")) {
      const content = line.startsWith("## ") ? line.slice(3) : line.slice(2);
      blocks.push(
        <div
          key={`h2-${i}`}
          className="font-semibold text-[var(--text-bright)] mt-2 mb-0.5"
          style={{ fontSize: "var(--fs-md)" }}
        >
          {renderInline(content, `h2-${i}`)}
        </div>
      );
    } else if (line.startsWith("> ")) {
      blocks.push(
        <div
          key={`bq-${i}`}
          className="pl-2 my-0.5 border-l-2 border-[var(--primary)]/60 text-[var(--text-secondary)] italic"
        >
          {renderInline(line.slice(2), `bq-${i}`)}
        </div>
      );
    } else if (/^\s*[-*+]\s+/.test(line)) {
      const indent = line.match(/^\s*/)?.[0].length ?? 0;
      const body = line.replace(/^\s*[-*+]\s+/, "");
      blocks.push(
        <div key={`li-${i}`} className="flex gap-1.5" style={{ paddingLeft: indent >= 2 ? 16 : 4 }}>
          <span className="text-[var(--primary)] shrink-0">•</span>
          <span className="break-words">{renderInline(body, `li-${i}`)}</span>
        </div>
      );
    } else if (line.trim() === "") {
      blocks.push(<div key={`sp-${i}`} className="h-1" />);
    } else {
      blocks.push(
        <div key={`p-${i}`} className="break-words leading-relaxed">
          {renderInline(line, `p-${i}`)}
        </div>
      );
    }
  });

  if (inCode && codeLines.length > 0) {
    blocks.push(
      <pre
        key="code-tail"
        className="my-1 p-2 rounded-[2px] bg-[var(--bg-surface)] border border-[var(--border)] overflow-x-auto font-mono text-[var(--text-primary)] selectable"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        {codeLines.join("\n")}
      </pre>
    );
  }

  return <div className="space-y-0.5 selectable">{blocks}</div>;
};
