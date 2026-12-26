/**
 * 查看器窗口共享的类型定义。
 */

export type SortDir = "asc" | "desc";

export interface SuggestItem {
  type_id: number;
  zh_name?: string;
  en_name?: string;
  name?: string;
  icon_url?: string;
}
