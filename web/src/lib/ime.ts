/**
 * 中文/日文/韩文等输入法（IME）组合输入 Enter 按键判断工具。
 */

import type React from "react";

/**
 * 判断键盘事件是否为输入法候选确认的 Enter，若是则返回 true 以避免误触发提交或换行操作。
 */
export function isImeEnter(e: React.KeyboardEvent): boolean {
  return (
    e.key === "Enter" &&
    (e.nativeEvent.isComposing || e.keyCode === 229)
  );
}

/**
 * 判断键盘事件是否为非输入法组合态的普通 Enter 提交键。
 */
export function isPlainEnter(e: React.KeyboardEvent): boolean {
  return e.key === "Enter" && !e.nativeEvent.isComposing && e.keyCode !== 229;
}
