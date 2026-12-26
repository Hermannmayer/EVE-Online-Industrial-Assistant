import { dialog } from "electron";
import { autoUpdater } from "electron-updater";

export function setupAutoUpdater(): void {
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;
  autoUpdater.on("error", (error) => console.error("[updater]", error));
  autoUpdater.on("update-available", (info) => console.log(`[updater] 发现新版本 ${info.version}`));
  autoUpdater.on("update-downloaded", async (info) => {
    const choice = await dialog.showMessageBox({
      type: "info",
      title: "更新已就绪",
      message: `新版本 ${info.version} 已下载完成`,
      detail: "重启应用以完成安装，或稍后在退出时自动安装。",
      buttons: ["立即重启安装", "稍后"],
      defaultId: 0,
      cancelId: 1,
    });
    if (choice.response === 0) autoUpdater.quitAndInstall(false, true);
  });
  void autoUpdater.checkForUpdatesAndNotify().catch((error: unknown) => {
    console.error("[updater] 检查更新失败", error);
  });
}
