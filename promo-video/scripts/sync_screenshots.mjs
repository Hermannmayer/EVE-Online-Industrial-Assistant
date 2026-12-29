/**
 * 从仓库 docs/public/screenshots/ 同步高清演示截图到 promo-video/public/screenshots/（不入库副本）。
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, "..", "..", "docs", "public", "screenshots");
const dstDir = path.resolve(__dirname, "..", "public", "screenshots");

if (!fs.existsSync(srcDir)) {
  console.error(`Source screenshots directory not found: ${srcDir}`);
  process.exit(1);
}

fs.mkdirSync(dstDir, { recursive: true });
fs.cpSync(srcDir, dstDir, { recursive: true, force: true });
console.log(`Synced screenshots: ${srcDir} -> ${dstDir}`);
