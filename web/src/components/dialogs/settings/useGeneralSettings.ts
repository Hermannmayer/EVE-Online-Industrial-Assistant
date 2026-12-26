/**
 * 系统设置对话框「常规」分组的状态与保存逻辑。
 */

import { useEffect, useState } from "react";
import { apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";

export function useGeneralSettings(open: boolean, initialTab: number) {
  const fontSize = useShellStore((s) => s.fontSize);
  const autoUpdateEnabled = useShellStore((s) => s.autoUpdateEnabled);
  const updateInterval = useShellStore((s) => s.updateInterval);
  const setFontSize = useShellStore((s) => s.setFontSize);

  const [intervalDraft, setIntervalDraft] = useState(updateInterval);
  const [fontDraft, setFontDraft] = useState(fontSize);
  const [autoDraft, setAutoDraft] = useState(autoUpdateEnabled);
  const [aboutVisible, setAboutVisible] = useState(false);

  const generalDirty =
    intervalDraft !== updateInterval || fontDraft !== fontSize || autoDraft !== autoUpdateEnabled;

  useEffect(() => {
    if (!open) return;
    setAboutVisible(false);
    setIntervalDraft(updateInterval);
    setFontDraft(fontSize);
    setAutoDraft(autoUpdateEnabled);
  }, [open, initialTab]);

  const applyGeneral = async () => {
    setFontSize(fontDraft);
    await apiSend("PATCH", "/api/system/settings", {
      auto_update_enabled: autoDraft,
      update_interval: intervalDraft,
      font_size: fontDraft,
    });
    useShellStore.setState((st) => ({
      autoUpdateEnabled: autoDraft,
      updateInterval: intervalDraft,
      settingsRaw: { ...st.settingsRaw, auto_update_enabled: autoDraft, update_interval: intervalDraft, font_size: fontDraft },
    }));
  };

  return {
    generalDirty,
    intervalDraft,
    setIntervalDraft,
    fontDraft,
    setFontDraft,
    autoDraft,
    setAutoDraft,
    aboutVisible,
    setAboutVisible,
    applyGeneral,
  };
}

export type GeneralSettingsController = ReturnType<typeof useGeneralSettings>;
