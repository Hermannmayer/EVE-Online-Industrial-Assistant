/** 基于 react-markdown + remark-gfm 的安全 Markdown 渲染（零 dangerouslySetInnerHTML），支持粘性表格导出与实体胶囊回调。 */
import React, { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import type { Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { useTranslation } from "react-i18next";
import i18n from "../../../i18n";
import { copyToClipboard } from "../../../lib/desktop";

export type MarkdownEntityType = "plan" | "contract" | "item";

export interface MarkdownEntityPayload {
  type: MarkdownEntityType;
  value: string;
}

export interface SafeMarkdownProps {
  text: string;
  onEntityClick?: (entity: MarkdownEntityPayload) => void;
}

function inferEntityType(beforeText: string): MarkdownEntityType {
  const tail = beforeText.slice(-16).toLowerCase();
  if (/合同|contract|契约/.test(tail)) return "contract";
  if (/物品|商品|材料|type_?id|item/.test(tail)) return "item";
  return "plan";
}

function renderTextWithEntities(
  text: string,
  onEntityClick: ((entity: MarkdownEntityPayload) => void) | undefined,
  keyPrefix: string
): React.ReactNode {
  if (!onEntityClick || !text.includes("#")) return text;
  const regex = /#(\d{1,12})\b/g;
  const nodes: React.ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null = null;
  let idx = 0;

  while ((match = regex.exec(text)) !== null) {
    const start = match.index;
    const value = match[1];
    if (start > lastIndex) {
      nodes.push(text.slice(lastIndex, start));
    }
    const type = inferEntityType(text.slice(0, start));
    const token = `#${value}`;
    nodes.push(
      <button
        key={`${keyPrefix}-ent-${idx++}`}
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onEntityClick({ type, value });
        }}
        title={i18n.t("common.ai.markdown.viewEntity", {
          type:
            type === "contract"
              ? i18n.t("common.ai.markdown.entityContract")
              : type === "item"
                ? i18n.t("common.ai.markdown.entityItem")
                : i18n.t("common.ai.markdown.entityPlan"),
          token,
        })}
        className="inline-flex items-center px-1 py-0 mx-0.5 rounded-[2px] border border-[var(--accent-cyan)]/60 bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] hover:border-[var(--accent-cyan)] hover:bg-[var(--bg-surface)] cursor-pointer font-mono leading-tight align-baseline"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        {token}
      </button>
    );
    lastIndex = start + token.length;
  }

  if (lastIndex === 0) return text;
  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

function mapEntityChildren(
  children: React.ReactNode,
  onEntityClick: ((entity: MarkdownEntityPayload) => void) | undefined,
  keyPrefix: string
): React.ReactNode {
  if (!onEntityClick) return children;
  return React.Children.map(children, (child, idx) => {
    if (typeof child === "string") {
      return renderTextWithEntities(child, onEntityClick, `${keyPrefix}-${idx}`);
    }
    return child;
  });
}

function csvEscape(cell: string): string {
  let cleaned = cell.replace(/\r?\n/g, " ").trim();
  if (/^[=+\-@\t\r]/.test(cleaned)) {
    cleaned = `'${cleaned}`;
  }
  if (/[",]/.test(cleaned)) {
    return `"${cleaned.replace(/"/g, '""')}"`;
  }
  return cleaned;
}

function mdCellEscape(cell: string): string {
  return cell.replace(/\r?\n/g, " ").replace(/\|/g, "\\|").trim();
}

function extractTableMatrix(tableEl: HTMLTableElement | null): { headers: string[]; rows: string[][] } {
  if (!tableEl) return { headers: [], rows: [] };
  const readRowCells = (row: Element) =>
    Array.from(row.querySelectorAll("th,td")).map((cell) => (cell.textContent ?? "").replace(/\s+/g, " ").trim());

  const theadRows = Array.from(tableEl.querySelectorAll("thead tr"));
  const tbodyRows = Array.from(tableEl.querySelectorAll("tbody tr"));
  const allRows = theadRows.length > 0 || tbodyRows.length > 0
    ? [...theadRows, ...tbodyRows]
    : Array.from(tableEl.querySelectorAll("tr"));

  if (allRows.length === 0) return { headers: [], rows: [] };
  const headers = readRowCells(allRows[0]);
  const rows = allRows.slice(1).map(readRowCells);
  return { headers, rows };
}

function matrixToCsv(headers: string[], rows: string[][]): string {
  const lines = [headers, ...rows].filter((r) => r.length > 0).map((row) => row.map(csvEscape).join(","));
  return lines.join("\n");
}

function matrixToMarkdown(headers: string[], rows: string[][]): string {
  if (headers.length === 0 && rows.length === 0) return "";
  const colCount = Math.max(headers.length, ...rows.map((r) => r.length), 0);
  const pad = (r: string[]) => Array.from({ length: colCount }, (_, i) => mdCellEscape(r[i] ?? ""));
  const lines = [
    `| ${pad(headers).join(" | ")} |`,
    `| ${Array.from({ length: colCount }, () => "---").join(" | ")} |`,
    ...rows.map((row) => `| ${pad(row).join(" | ")} |`),
  ];
  return lines.join("\n");
}

const CodeBlock: React.FC<{ language?: string; code: string }> = ({ language, code }) => {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopy = async () => {
    const ok = await copyToClipboard(code);
    if (!ok) return;
    setCopied(true);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      setCopied(false);
    }, 1500);
  };

  return (
    <div className="my-1.5 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] overflow-hidden">
      <div
        className="flex items-center justify-between gap-2 px-2 py-0.5 bg-[var(--bg-surface-light)] border-b border-[var(--border)] text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        <span className="font-mono uppercase tracking-wide opacity-80">{language || "code"}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="px-1.5 py-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:border-[var(--primary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors"
        >
          {copied ? t("common.ai.markdown.copied") : t("common.ai.markdown.copy")}
        </button>
      </div>
      <pre
        className="p-2 overflow-x-auto font-mono text-[var(--text-primary)] selectable leading-snug"
        style={{ fontSize: "var(--fs-sm)" }}
      >
        <code>{code}</code>
      </pre>
    </div>
  );
};

const MarkdownTable: React.FC<{ children?: React.ReactNode }> = ({ children }) => {
  const { t } = useTranslation();
  const tableRef = useRef<HTMLTableElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const [copiedType, setCopiedType] = useState<"csv" | "md" | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleExport = async (kind: "csv" | "md") => {
    const { headers, rows } = extractTableMatrix(tableRef.current);
    const out = kind === "csv" ? matrixToCsv(headers, rows) : matrixToMarkdown(headers, rows);
    if (!out) return;
    const ok = await copyToClipboard(out);
    if (!ok) return;
    setCopiedType(kind);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      timerRef.current = null;
      setCopiedType((cur) => (cur === kind ? null : cur));
    }, 1500);
  };

  return (
    <div className="my-1.5 border border-[var(--border)] rounded-[2px] bg-[var(--bg-surface)] overflow-hidden">
      <div
        className="flex items-center justify-between gap-2 px-2 py-0.5 border-b border-[var(--border)] bg-[var(--bg-surface-light)] text-[var(--text-secondary)]"
        style={{ fontSize: "var(--fs-xs)" }}
      >
        <span className="opacity-75 font-mono">TABLE</span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => void handleExport("csv")}
            className="px-1.5 py-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:border-[var(--primary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors"
          >
            {copiedType === "csv" ? t("common.ai.markdown.copiedCsv") : t("common.ai.markdown.copyCsv")}
          </button>
          <button
            type="button"
            onClick={() => void handleExport("md")}
            className="px-1.5 py-0 rounded-[2px] border border-[var(--border)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:border-[var(--primary)] hover:text-[var(--text-bright)] cursor-pointer transition-colors"
          >
            {copiedType === "md" ? t("common.ai.markdown.copiedMd") : t("common.ai.markdown.copyMd")}
          </button>
        </div>
      </div>
      <div className="overflow-x-auto max-h-[360px] overflow-y-auto">
        <table
          ref={tableRef}
          className="w-full border-collapse text-left selectable"
          style={{ fontSize: "var(--fs-sm)" }}
        >
          {children}
        </table>
      </div>
    </div>
  );
};

export const SafeMarkdown: React.FC<SafeMarkdownProps> = ({ text, onEntityClick }) => {
  const components = useMemo<Components>(
    () => ({
      h1: ({ children }) => (
        <div
          className="font-semibold text-[var(--text-bright)] mt-2 mb-0.5"
          style={{ fontSize: "var(--fs-md)" }}
        >
          {mapEntityChildren(children, onEntityClick, "h1")}
        </div>
      ),
      h2: ({ children }) => (
        <div
          className="font-semibold text-[var(--text-bright)] mt-2 mb-0.5"
          style={{ fontSize: "var(--fs-md)" }}
        >
          {mapEntityChildren(children, onEntityClick, "h2")}
        </div>
      ),
      h3: ({ children }) => (
        <div
          className="font-semibold text-[var(--primary)] mt-1.5 mb-0.5"
          style={{ fontSize: "var(--fs-base)" }}
        >
          {mapEntityChildren(children, onEntityClick, "h3")}
        </div>
      ),
      h4: ({ children }) => (
        <div
          className="font-semibold text-[var(--text-primary)] mt-1.5 mb-0.5"
          style={{ fontSize: "var(--fs-base)" }}
        >
          {mapEntityChildren(children, onEntityClick, "h4")}
        </div>
      ),
      p: ({ children }) => (
        <p className="break-words leading-relaxed my-0.5">
          {mapEntityChildren(children, onEntityClick, "p")}
        </p>
      ),
      strong: ({ children }) => (
        <strong className="font-semibold text-[var(--text-bright)]">
          {mapEntityChildren(children, onEntityClick, "b")}
        </strong>
      ),
      del: ({ children }) => (
        <del className="line-through text-[var(--text-secondary)] opacity-80">
          {mapEntityChildren(children, onEntityClick, "del")}
        </del>
      ),
      hr: () => <hr className="my-1.5 border-[var(--border)]" />,
      blockquote: ({ children }) => (
        <blockquote className="pl-2 my-1 border-l-2 border-[var(--primary)]/60 text-[var(--text-secondary)] italic">
          {children}
        </blockquote>
      ),
      ul: ({ children }) => <ul className="list-disc pl-4 my-1 space-y-0.5">{children}</ul>,
      ol: ({ children }) => <ol className="list-decimal pl-4 my-1 space-y-0.5">{children}</ol>,
      li: ({ children, className }) => {
        const isTask = typeof className === "string" && className.includes("task-list-item");
        return (
          <li className={`break-words leading-relaxed ${isTask ? "list-none -ml-3 flex items-start gap-1.5" : ""}`}>
            {mapEntityChildren(children, onEntityClick, "li")}
          </li>
        );
      },
      input: ({ type, checked, ...rest }) => {
        if (type === "checkbox") {
          return (
            <input
              type="checkbox"
              checked={Boolean(checked)}
              readOnly
              className="mt-1 accent-[var(--primary)] shrink-0"
              aria-readonly="true"
            />
          );
        }
        return <input type={type} {...rest} />;
      },
      a: ({ href, children }) => {
        const safeHref = href && /^(https?:|mailto:|#)/i.test(href) ? href : undefined;
        const isExternal = Boolean(safeHref && /^https?:/i.test(safeHref));
        return (
          <a
            href={safeHref}
            target={isExternal ? "_blank" : undefined}
            rel={isExternal ? "noopener noreferrer" : undefined}
            className="text-[var(--accent-cyan)] underline decoration-[var(--accent-cyan)]/50 hover:decoration-[var(--accent-cyan)] break-all"
          >
            {children}
          </a>
        );
      },
      pre: ({ children }) => <>{children}</>,
      code: ({ className, children }) => {
        const rawText = String(children ?? "");
        const match = /language-([^\s]+)/.exec(className || "");
        const isBlock = Boolean(match) || rawText.includes("\n");
        if (isBlock) {
          return <CodeBlock language={match?.[1]} code={rawText.replace(/\n$/, "")} />;
        }
        return (
          <code
            className="px-1 py-0.2 rounded-[2px] bg-[var(--bg-surface-light)] text-[var(--accent-cyan)] font-mono"
            style={{ fontSize: "var(--fs-sm)" }}
          >
            {rawText}
          </code>
        );
      },
      table: ({ children }) => <MarkdownTable>{children}</MarkdownTable>,
      thead: ({ children }) => (
        <thead className="sticky top-0 bg-[var(--bg-surface-light)] z-10">{children}</thead>
      ),
      tbody: ({ children }) => <tbody>{children}</tbody>,
      tr: ({ children }) => (
        <tr className="border-b border-[var(--border)]/60 last:border-b-0 hover:bg-[var(--bg-surface-light)]/50">
          {children}
        </tr>
      ),
      th: ({ children }) => (
        <th className="px-2 py-1 font-semibold text-[var(--text-bright)] border-r border-[var(--border)]/50 last:border-r-0 whitespace-nowrap">
          {mapEntityChildren(children, onEntityClick, "th")}
        </th>
      ),
      td: ({ children }) => (
        <td className="px-2 py-1 text-[var(--text-primary)] border-r border-[var(--border)]/40 last:border-r-0 align-top whitespace-nowrap">
          {mapEntityChildren(children, onEntityClick, "td")}
        </td>
      ),
    }),
    [onEntityClick]
  );

  return (
    <div className="space-y-0.5 selectable break-words">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text.replace(/\r\n/g, "\n")}
      </ReactMarkdown>
    </div>
  );
};
