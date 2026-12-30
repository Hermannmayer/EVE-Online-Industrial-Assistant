/** AI 上下文胶囊类型定义叶模块（打破 useShellStore ↔ aiBridge 唯一 TS 循环依赖）。 */

export interface AiContextPill {
  id: string;
  label: string;
  type: string;
  data?: Record<string, unknown>;
}
