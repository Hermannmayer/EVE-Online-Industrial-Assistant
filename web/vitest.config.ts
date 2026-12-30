import os from "node:os";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

const isCi = Boolean(process.env.CI);
if (!isCi) {
  try {
    os.setPriority(0, os.constants.priority.PRIORITY_BELOW_NORMAL);
  } catch {
    // 某些受限环境不允许修改进程优先级，忽略即可
  }
}
const localMaxWorkers = Math.max(2, Math.min(4, Math.floor(os.cpus().length / 2)));

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    ...(isCi ? {} : { maxWorkers: localMaxWorkers }),
    globals: false,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    clearMocks: true,
    restoreMocks: true,
    mockReset: true,
    testTimeout: 10000,
  },
});
