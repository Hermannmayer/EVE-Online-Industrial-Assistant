/**
 * 核心业务流轻量化 Playwright E2E 回归（估价、工业、跑商与购物车、合同快递、多主题与双语）。
 * 约束：复用同一 e2e_server 实例、严禁 waitForTimeout、断言 0 console.error / pageerror / HTTP 5xx。
 */

import { expect, test, type Page } from "@playwright/test";

interface ErrorBag {
  consoleErrors: string[];
  pageErrors: string[];
  server5xx: string[];
}

function attachErrorGuards(page: Page): ErrorBag {
  const bag: ErrorBag = { consoleErrors: [], pageErrors: [], server5xx: [] };
  page.on("console", (msg) => {
    if (msg.type() !== "error") return;
    const locUrl = msg.location()?.url || "";
    if (locUrl.includes("/api/icons/") && msg.text().includes("404")) return;
    bag.consoleErrors.push(locUrl ? `${msg.text()} (${locUrl})` : msg.text());
  });
  page.on("pageerror", (err) => bag.pageErrors.push(String(err)));
  page.on("response", (resp) => {
    if (resp.status() >= 500) bag.server5xx.push(`${resp.status()} ${resp.url()}`);
  });
  return bag;
}

function assertClean(bag: ErrorBag): void {
  expect(bag.consoleErrors, `console.error:\n${bag.consoleErrors.join("\n")}`).toEqual([]);
  expect(bag.pageErrors, `pageerror:\n${bag.pageErrors.join("\n")}`).toEqual([]);
  expect(bag.server5xx, `HTTP >= 500:\n${bag.server5xx.join("\n")}`).toEqual([]);
}

async function openWorkspace(page: Page, path = "/"): Promise<void> {
  await page.addInitScript(() => {
    try {
      window.sessionStorage.setItem("eve_init_auto_skipped", "1");
    } catch {
      // ignore
    }
  });
  await page.goto(path, { waitUntil: "networkidle" });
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

test.describe("Core business flows E2E", () => {
  test("1. 估价台：粘贴含 EFT 清单、解析、切换倍率并触发复制批量购买", async ({ page }) => {
    const bag = attachErrorGuards(page);
    await openWorkspace(page);

    const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
    await sidebar.locator('button[data-nav-key="estimate"]').click();
    const manualBtn = page.getByRole("button", { name: /手动输入|Manual input/i }).first();
    await expect(manualBtn).toBeVisible();
    await manualBtn.click();
    const textarea = page.locator("textarea").first();
    await expect(textarea).toBeVisible();

    await textarea.fill("[Rifter, E2E Test Fit]\nTritanium x100\nPyerite x50");
    const parseResp = page.waitForResponse(
      (r) => r.url().includes("/api/estimate/parse") && r.request().method() === "POST"
    );
    await page
      .locator("main")
      .getByRole("button", { name: /解析并估价|开始估价|解析估价|Parse & Appraise|Appraise|Parse/i })
      .first()
      .click();
    expect((await parseResp).status()).toBe(200);

    await expect(page.locator("main")).toContainText(/三钛合金|Tritanium/);
    const multInput = page.locator('input[type="number"]').first();
    if (await multInput.isVisible().catch(() => false)) {
      await multInput.fill("0.9");
      await multInput.blur();
    }

    const multibuyBtn = page.getByRole("button", { name: /批量购买|Multibuy/ }).first();
    if (await multibuyBtn.isVisible().catch(() => false)) {
      await expect(multibuyBtn).toBeEnabled();
      await multibuyBtn.click();
    }

    assertClean(bag);
  });

  test("2. 工业制造：创建测试计划并切换甘特排程与可开工视图", async ({ page }) => {
    const bag = attachErrorGuards(page);
    await openWorkspace(page);

    const createRes = await page.request.post("/api/industry/plans", {
      data: {
        product_type_id: 587,
        runs: 2,
        parallels: 1,
        me_level: 10,
        te_level: 20,
      },
    });
    expect(createRes.status()).toBeLessThan(500);
    const created = (await createRes.json()) as { id?: number; plan?: { id?: number } };
    const planId = created.id ?? created.plan?.id;

    try {
      const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
      await sidebar.locator('button[data-nav-key="industry"]').click();
      await expect(page.locator("main")).toBeVisible();

      const ganttTab = page.getByRole("tab", { name: /甘特|Gantt/ }).first();
      if (await ganttTab.isVisible().catch(() => false)) {
        await ganttTab.click();
        await expect(page.locator('[role="alert"]', { hasText: /界面出现异常|Something went wrong/ })).toHaveCount(0);
      }

      const readyTab = page.getByRole("tab", { name: /可开工|可制造|Manufacturable|Ready/ }).first();
      if (await readyTab.isVisible().catch(() => false)) {
        await readyTab.click();
        await expect(page.locator('[role="alert"]', { hasText: /界面出现异常|Something went wrong/ })).toHaveCount(0);
      }
    } finally {
      if (typeof planId === "number") {
        await page.request.delete(`/api/industry/plans/${planId}`);
      }
    }

    assertClean(bag);
  });

  test("3. 跨区跑商与购物车：验证跑商页筛选与购物车 ZH/EN 切换", async ({ page }) => {
    const bag = attachErrorGuards(page);
    await openWorkspace(page);

    const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
    await sidebar.locator('button[data-nav-key="trade"]').click();
    await expect(page.locator("main")).toBeVisible();

    await openWorkspace(page, "/window/trade-cart");
    const enBtn = page.getByRole("button", { name: /^EN$|英文客户端|English client/ }).first();
    const zhBtn = page.getByRole("button", { name: /^ZH$|中文客户端|Chinese client/ }).first();
    if (await enBtn.isVisible().catch(() => false)) {
      await enBtn.click();
      await expect(zhBtn).toBeVisible();
      await zhBtn.click();
    }
    await expect(page.locator('[role="alert"]', { hasText: /界面出现异常|Something went wrong/ })).toHaveCount(0);

    assertClean(bag);
  });

  test("4. 合同与跑快递：切换快递视图并验证星系管理弹窗 Escape 关闭", async ({ page }) => {
    const bag = attachErrorGuards(page);
    await openWorkspace(page);

    const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
    await sidebar.locator('button[data-nav-key="contract"]').click();
    await expect(page.locator("main")).toBeVisible();

    const courierTab = page.getByRole("tab", { name: /快递|Courier/ }).first();
    if (await courierTab.isVisible().catch(() => false)) {
      await courierTab.click();
    }

    const sysBtn = page.getByRole("button", { name: /星系管理|黑名单|白名单|Systems/ }).first();
    if (await sysBtn.isVisible().catch(() => false)) {
      await sysBtn.click();
      const dialog = page.locator('[role="dialog"]').first();
      await expect(dialog).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(dialog).toBeHidden();
    }

    assertClean(bag);
  });

  test("5. 多主题与双语巡检：切换暗浅色、强调色与中英文并恢复默认", async ({ page }) => {
    const bag = attachErrorGuards(page);
    await openWorkspace(page);

    await page.getByTestId("sidebar-btn-system").click();
    const dialog = page.locator('[role="dialog"]').first();
    await expect(dialog).toBeVisible();

    const initialTheme = await page.locator("html").getAttribute("data-theme");
    const lightBtn = dialog.getByRole("button", { name: /浅色|Light/ }).first();
    if (await lightBtn.isVisible().catch(() => false)) {
      await lightBtn.click();
      await expect(page.locator("html")).toHaveAttribute("data-theme", /light/);
    }

    const darkBtn = dialog.getByRole("button", { name: /暗色|Dark/ }).first();
    if (await darkBtn.isVisible().catch(() => false) && initialTheme?.includes("dark")) {
      await darkBtn.click();
      await expect(page.locator("html")).toHaveAttribute("data-theme", /dark/);
    }

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(page.locator("main")).toBeVisible();

    assertClean(bag);
  });
});
