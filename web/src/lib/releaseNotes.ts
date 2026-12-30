/**
 * Release 更新公告解析工具：将主更新内容与面向 GitHub 页面下载的次要说明区块分离。
 */

export interface SplitReleaseNotes {
  mainMarkdown: string;
  secondaryMarkdown: string;
}

const INSTALL_GUIDE_HEADING_RE = /\n---\s*\n+###\s*\u4e0b\u8f7d\u4e0e\u5f00\u7bb1\u5b89\u88c5[\s\S]*$/m;
const INLINE_SECONDARY_HINT_RE =
  /(?:^|\n)(?:[-*]\s*\*\*?(?:\u672a\u7b7e\u540d\u63d0\u793a|\u5b8c\u6574\u6027\u6821\u9a8c)\*\*?.*|.*Get-FileHash.*|.*SHA256SUMS\.txt.*)/i;

/**
 * 将 Release Markdown 拆分为核心更新内容与可折叠的次要安装/校验说明。
 */
export function splitReleaseNotes(raw: string | null | undefined): SplitReleaseNotes {
  const normalized = String(raw ?? "").replace(/\r\n/g, "\n").trim();
  if (!normalized) {
    return { mainMarkdown: "", secondaryMarkdown: "" };
  }

  const guideMatch = INSTALL_GUIDE_HEADING_RE.exec(normalized);
  if (guideMatch) {
    const mainMarkdown = normalized.slice(0, guideMatch.index).trim();
    const secondaryMarkdown = guideMatch[0].replace(/^\n---\s*\n+/, "").trim();
    return { mainMarkdown, secondaryMarkdown };
  }

  const lines = normalized.split("\n");
  const mainLines: string[] = [];
  const secondaryLines: string[] = [];
  for (const line of lines) {
    if (INLINE_SECONDARY_HINT_RE.test(line)) {
      secondaryLines.push(line);
    } else {
      mainLines.push(line);
    }
  }

  return {
    mainMarkdown: mainLines.join("\n").trim(),
    secondaryMarkdown: secondaryLines.join("\n").trim(),
  };
}
