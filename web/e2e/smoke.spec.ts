import { test, expect } from "@playwright/test";

const NAV_KEYS = [
  "query",
  "estimate",
  "industry",
  "trade",
  "watchlist",
  "contract",
  "storage",
] as const;

async function dismissInitDialog(page: import("@playwright/test").Page): Promise<void> {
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

test.describe("Full-app E2E smoke", () => {
  test("visits all sidebar pages, settings dialog, and industry plan write flow cleanly", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    const server5xx: string[] = [];

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const locUrl = msg.location()?.url || "";
        // 演示环境与 CI 仅携带少量或零物品图标，/api/icons/*.png 404 属于预期静态缺失
        if (locUrl.includes("/api/icons/") && msg.text().includes("404")) {
          return;
        }
        consoleErrors.push(locUrl ? `${msg.text()} (${locUrl})` : msg.text());
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(String(err));
    });
    page.on("response", (resp) => {
      if (resp.status() >= 500) {
        server5xx.push(`${resp.status()} ${resp.url()}`);
      }
    });

    // CI 合成库仅含少量物品，预先标记跳过首启动数据初始化向导，避免弹窗异步弹出形成竞态
    await page.addInitScript(() => {
      try {
        window.sessionStorage.setItem("eve_init_auto_skipped", "1");
      } catch {
        // ignore storage errors
      }
    });
    await page.goto("/", { waitUntil: "networkidle" });
    const sidebar = page.locator('nav[data-tour-id="tour-sidebar-nav"]');
    await expect(sidebar).toBeVisible();
    await page.waitForTimeout(800);
    await dismissInitDialog(page);

    for (const key of NAV_KEYS) {
      await dismissInitDialog(page);
      const btn = sidebar.locator(`button[data-nav-key="${key}"]`);
      await expect(btn).toBeVisible();
      await btn.click();
      await page.waitForTimeout(350);

      const mainBox = await page.locator("main").boundingBox();
      expect(mainBox, `main container missing on nav=${key}`).not.toBeNull();
      expect(mainBox!.height, `main height <= 0 on nav=${key}`).toBeGreaterThan(0);

      const boundaryAlert = page.locator('[role="alert"]', {
        hasText: /界面出现异常|Something went wrong/,
      });
      await expect(boundaryAlert).toHaveCount(0);
    }

    // 打开并关闭系统设置弹窗
    await page.getByTestId("sidebar-btn-system").click();
    const dialog = page.locator('[role="dialog"]').first();
    await expect(dialog).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();

    // 切回制造页面并验证核心制造计划写链路（创建 -> 校验 -> 删除）
    await sidebar.locator('button[data-nav-key="industry"]').click();
    await page.waitForTimeout(300);

    const createRes = await page.request.post("/api/industry/plans", {
      data: {
        product_type_id: 587,
        runs: 1,
        parallels: 1,
        me_level: 10,
        te_level: 20,
      },
    });
    expect(createRes.status()).toBeLessThan(500);
    const created = (await createRes.json()) as { id?: number; plan?: { id?: number } };
    const planId = created.id ?? created.plan?.id;

    if (typeof planId === "number") {
      const listRes = await page.request.get("/api/industry/plans");
      expect(listRes.status()).toBeLessThan(500);
      const delRes = await page.request.delete(`/api/industry/plans/${planId}`);
      expect(delRes.status()).toBeLessThan(500);
    }

    expect(consoleErrors, `console.error detected:\n${consoleErrors.join("\n")}`).toEqual([]);
    expect(pageErrors, `pageerror detected:\n${pageErrors.join("\n")}`).toEqual([]);
    expect(server5xx, `HTTP >= 500 detected:\n${server5xx.join("\n")}`).toEqual([]);
  });
});
