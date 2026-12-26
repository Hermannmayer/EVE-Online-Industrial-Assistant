/**
 * 系统设置对话框的 AI 能力推断与备份条目格式化工具。
 */

import type { BackupItem } from "./types";
import i18n from "../../../i18n";

export const PROTOCOL_OPTIONS = [
  { value: "", labelKey: "dialogs.settings.helpers.protocolAuto" },
  { value: "openai_chat", labelKey: "dialogs.settings.helpers.protocolOpenAiChat" },
  { value: "openai_responses", labelKey: "dialogs.settings.helpers.protocolOpenAiResponses" },
  { value: "anthropic_messages", labelKey: "dialogs.settings.helpers.protocolAnthropicMessages" },
  { value: "local_http", labelKey: "dialogs.settings.helpers.protocolLocalHttp" },
];

const VISION_RE =
  /(?:^|[-_/.:])(?:gpt-4o|gpt-4\.1|gpt-5|o1|o3|o4|claude-3|claude-4|gemini|vl|vision|pixtral|llava|minicpm-v|qwen2\.5-vl|qwen3-vl|glm-4v|doubao-.*vision)(?:$|\b|[-_/.:])/i;
const CTX_SUFFIX_RE = /(?:^|[-_/.:])(\d+)(k|m)(?:$|[-_/.:])/i;

export function inferLocalModelCapabilities(modelId: string, providerId: string): { supports_image: boolean; context_window: number } {
  const low = (modelId || "").trim().toLowerCase();
  let supports_image = VISION_RE.test(low);
  if (providerId === "ark" && !low.includes("doubao")) supports_image = false;

  let context_window = 0;
  const m = CTX_SUFFIX_RE.exec(low);
  if (m) {
    const num = Number(m[1]);
    const unit = m[2].toLowerCase();
    if (unit === "m" && num >= 1 && num <= 10) context_window = num * 1_000_000;
    else if (unit === "k" && num >= 8 && num <= 2048) context_window = num * 1_000;
  } else if (["gemini-1.5", "gemini-2.0", "gemini-2.5", "gemini-3", "gemini-pro", "gemini-flash", "gpt-4.1", "qwen-long"].some((k) => low.includes(k))) {
    context_window = low.includes("gpt-4.1") ? 1_047_576 : 1_000_000;
  } else if (low.includes("gpt-5")) {
    context_window = 400_000;
  } else if (["claude", "o3", "o4", "o1"].some((k) => low.includes(k))) {
    context_window = 200_000;
  } else if (["qwen3", "qwen-plus", "qwen-max", "qwen-turbo", "qwen2.5", "qwq"].some((k) => low.includes(k))) {
    context_window = 131_072;
  } else if (["deepseek", "gpt-4o", "kimi", "moonshot", "glm-4", "glm-z1", "doubao", "grok", "llama-3", "mistral"].some((k) => low.includes(k))) {
    context_window = 128_000;
  } else if (providerId === "gemini") {
    context_window = 1_000_000;
  }
  return { supports_image, context_window };
}

export function formatBackupEntry(b: BackupItem): { path: string; name: string; meta: string } {
  if (typeof b === "string") {
    return { path: b, name: b.split(/[\\/]/).pop() || b, meta: "" };
  }
  const path = b.path ?? "";
  const name = b.filename || path.split(/[\\/]/).pop() || path;
  const kb = b.size_kb ?? (b.size ? Math.round(b.size / 1024) : 0);
  const metaParts: string[] = [];
  if (kb > 0) metaParts.push(kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} KB`);
  if (b.created_at) metaParts.push(b.created_at);
  else if (typeof b.mtime === "number" && b.mtime > 0) {
    metaParts.push(new Date(b.mtime * 1000).toLocaleString(i18n.resolvedLanguage || i18n.language || "zh-CN"));
  }
  return { path, name, meta: metaParts.join(" · ") };
}
