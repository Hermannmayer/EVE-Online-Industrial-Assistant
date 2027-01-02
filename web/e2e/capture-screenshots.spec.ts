import { test, expect, type Page } from "@playwright/test";
import path from "node:path";
import fs from "node:fs";

const ENABLED = process.env.CAPTURE_SHOTS === "1";
const SHOT_THEME = process.env.SHOT_THEME === "light" ? "rhine-lab-light" : "rhine-lab-dark";
const SHOT_LANG = process.env.SHOT_LANG === "en-US" ? "en-US" : "zh-CN";
const OUT_DIR = process.env.SHOT_OUT
  ? path.resolve(process.env.SHOT_OUT)
  : path.resolve(
      process.cwd(),
      "..",
      "docs",
      "public",
      "screenshots",
      SHOT_LANG === "en-US" ? "en" : ""
    );

async function dismissInitDialog(page: Page): Promise<void> {
  const initDialog = page.locator('[role="dialog"]').first();
  if (await initDialog.isVisible().catch(() => false)) {
    const closeBtn = initDialog
      .getByRole("button", { name: /Close|关闭|Continue in background|后台继续/ })
      .first();
    if (await closeBtn.isVisible().catch(() => false)) {
      await closeBtn.click();
    } else {
      await page.keyboard.press("Escape");
    }
    await expect(initDialog).toBeHidden();
  }
}

async function dismissOnboardingCard(page: Page): Promise<void> {
  const hideBtn = page.getByRole("button", { name: /Don't show again|不再显示/ }).first();
  if (await hideBtn.isVisible().catch(() => false)) {
    await hideBtn.click();
    await expect(hideBtn).toBeHidden().catch(() => {});
  }
}

async function shot(page: Page, filename: string): Promise<void> {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  await page.screenshot({
    path: path.join(OUT_DIR, filename),
    fullPage: false,
    animations: "disabled",
  });
}

test.describe("Demo screenshots capture", () => {
  test.skip(!ENABLED, "Set CAPTURE_SHOTS=1 via scripts/capture_demo_screenshots.py to run");
  test.use({ locale: SHOT_LANG });

  test("captures 7 showcase screenshots", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.addInitScript(
      ({ lang }) => {
        window.localStorage.setItem("eve_ui_language", lang);
      },
      { lang: SHOT_LANG }
    );

    // 先通过 API 写入目标主题与语言（后端仅支持 PATCH）
    await page.goto("/", { waitUntil: "domcontentloaded" });
    const patchResp = await page.request.patch("/api/system/settings", {
      data: {
        theme: SHOT_THEME,
        language: SHOT_LANG,
      },
    });
    expect(patchResp.ok()).toBeTruthy();
    await page.reload({ waitUntil: "networkidle" });
    const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
    await expect(sidebar).toBeVisible();
    await expect(sidebar.locator('button[data-nav-key="industry"]')).toContainText(
      SHOT_LANG === "en-US" ? /Industry/ : /工业制造/
    );
    await page.waitForTimeout(1000);
    await dismissInitDialog(page);
    await dismissOnboardingCard(page);

    // 1. 制造计划主界面
    await sidebar.locator('button[data-nav-key="industry"]').click();
    await page.waitForTimeout(900);
    await dismissInitDialog(page);
    await shot(page, "industry.png");

    // 2. 甘特图视图
    const ganttBtn = page
      .locator("main")
      .getByRole("tab", { name: /甘特|Gantt/i })
      .first();
    if (await ganttBtn.isVisible().catch(() => false)) {
      await ganttBtn.click();
      await page.waitForTimeout(900);
    }
    await shot(page, "industry-gantt.png");

    // 3. 可制造筛选视图（按日利润降序，优先展示满数据与图标的高利润物品）
    const mfgBtn = page
      .locator("main")
      .getByRole("tab", { name: /可制造|Manufacturable|All items/i })
      .first();
    if (await mfgBtn.isVisible().catch(() => false)) {
      await mfgBtn.click();
      await page.waitForTimeout(1600);
    } else {
      await page.goto("/window/manufacturable", { waitUntil: "networkidle" });
      await page.waitForTimeout(1600);
    }
    const dailyProfitHeader = page
      .locator("main, table, [role='columnheader'], th")
      .getByText(/^(日利润\/天|Daily profit)$/i)
      .first();
    if (await dailyProfitHeader.isVisible().catch(() => false)) {
      await dailyProfitHeader.click();
      await page.waitForTimeout(700);
    }
    await shot(page, "manufacturable.png");

    if (!page.url().endsWith("/")) {
      await page.goto("/", { waitUntil: "networkidle" });
      await page.waitForTimeout(600);
      await dismissInitDialog(page);
    }

    // 4. 跨区贸易 / 市场与贸易（等待跑商扫描结果渲染，限定 main 内贸易刷新按钮避免误点顶栏）
    await sidebar.locator('button[data-nav-key="trade"]').click();
    await page.waitForLoadState("networkidle").catch(() => {});
    const refreshTrade = page
      .locator("main")
      .locator('button[title*="Refresh"], button[title*="刷新"]')
      .first();
    if (
      (await page.locator("main .tabular-nums").count().catch(() => 0)) === 0 &&
      (await refreshTrade.isVisible().catch(() => false))
    ) {
      await refreshTrade.click().catch(() => {});
      await page.waitForLoadState("networkidle").catch(() => {});
    }
    await shot(page, "trade.png");

    // 5. 合同页面（点击第一条合同展开下方明细）
    await sidebar.locator('button[data-nav-key="contract"]').click();
    await page.waitForLoadState("networkidle").catch(() => {});
    const firstContractRow = page.locator("main tbody tr").first();
    if (await firstContractRow.isVisible().catch(() => false)) {
      await firstContractRow.click();
      await page.waitForTimeout(400);
    }
    await shot(page, "contract.png");

    // 6. 仓库页面
    await sidebar.locator('button[data-nav-key="storage"]').click();
    await page.waitForLoadState("networkidle").catch(() => {});
    await shot(page, "storage.png");

    // 7. 仓库 + AI 助手停靠栏
    const aiBtn = page.getByRole("button", { name: /AI\s*(助手|Assistant)/i }).first();
    if (await aiBtn.isVisible().catch(() => false)) {
      await aiBtn.click();
      await page.waitForTimeout(300);
    }
    await shot(page, "storage-ai.png");
  });
});
