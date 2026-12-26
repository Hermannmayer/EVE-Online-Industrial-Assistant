/**
 * 系统设置对话框「AI」分组的配置状态、探测、测试与保存逻辑。
 */

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { apiGet, apiSend } from "../../../lib/api";
import { useShellStore } from "../../../stores/useShellStore";
import { inferLocalModelCapabilities } from "./helpers";
import type { AiConfigResp, AiProviderPreset, AiUsageResp } from "./types";

export type AiProviderHint = "" | "localNoKey" | "noModelList" | "localDetected";
export type AiStatusTone = "success" | "error";

export function useAiSettings(open: boolean, initialTab: number) {
  const { t } = useTranslation();
  const tRef = useRef(t);
  tRef.current = t;

  const [aiProviders, setAiProviders] = useState<AiProviderPreset[]>([]);
  const [aiProvider, setAiProvider] = useState("custom");
  const [aiProtocol, setAiProtocol] = useState("");
  const [aiBaseUrl, setAiBaseUrl] = useState("https://api.deepseek.com/v1");
  const [lastPresetUrl, setLastPresetUrl] = useState("https://api.deepseek.com/v1");
  const [aiModel, setAiModel] = useState("deepseek-chat");
  const [aiFastModel, setAiFastModel] = useState("");
  const [aiModels, setAiModels] = useState<string[]>([]);
  const [aiApiKey, setAiApiKey] = useState("");
  const [aiKeyMasked, setAiKeyMasked] = useState("");
  const [aiMaxTokens, setAiMaxTokens] = useState(8192);
  const [aiTemp, setAiTemp] = useState(0.3);
  const [aiContextWindow, setAiContextWindow] = useState(0);
  const [aiTimeout, setAiTimeout] = useState(60);
  const [aiSupportsImage, setAiSupportsImage] = useState(false);
  const [aiAllowLan, setAiAllowLan] = useState(false);
  const [aiPriceIn, setAiPriceIn] = useState(1.0);
  const [aiPriceOut, setAiPriceOut] = useState(4.0);
  const [aiStatus, setAiStatus] = useState("");
  const [aiStatusTone, setAiStatusTone] = useState<AiStatusTone>("success");
  const [aiProviderHint, setAiProviderHint] = useState<AiProviderHint>("");
  const [aiFetchingModels, setAiFetchingModels] = useState(false);
  const [aiTesting, setAiTesting] = useState(false);
  const [aiDirty, setAiDirty] = useState(false);
  const [aiUsageText, setAiUsageText] = useState("");
  const [promptPreviewVisible, setPromptPreviewVisible] = useState(false);
  const [promptPreviewText, setPromptPreviewText] = useState("");

  useEffect(() => {
    if (!open) return;

    setAiStatus("");
    setAiProviderHint("");
    setAiApiKey("");
    setAiDirty(false);
    setPromptPreviewVisible(false);

    void apiGet<AiConfigResp>("/api/ai/config")
      .then((cfg) => {
        setAiProviders(cfg.providers || []);
        setAiProvider(cfg.provider || "custom");
        setAiProtocol(cfg.protocol || "");
        setAiBaseUrl(cfg.base_url || "");
        setLastPresetUrl(cfg.base_url || "");
        setAiModel(cfg.model || "");
        setAiFastModel(cfg.fast_model || "");
        setAiModels(cfg.models || []);
        setAiKeyMasked(cfg.api_key_masked || "");
        setAiMaxTokens(cfg.max_tokens || 8192);
        setAiTemp(cfg.temperature ?? 0.3);
        setAiContextWindow(cfg.context_window || 0);
        setAiTimeout(Number(cfg.timeout) > 0 ? Math.min(300, Math.max(10, Number(cfg.timeout))) : 60);
        setAiSupportsImage(Boolean(cfg.supports_image));
        setAiAllowLan(Boolean(cfg.allow_lan));
        setAiPriceIn(cfg.price_in !== undefined ? Number(cfg.price_in) : 1.0);
        setAiPriceOut(cfg.price_out !== undefined ? Number(cfg.price_out) : 4.0);
        setAiDirty(false);
      })
      .catch(() => {});

    void apiGet<AiUsageResp>("/api/ai/usage")
      .then((u) => {
        if (u.usage_text) setAiUsageText(u.usage_text);
        else {
          const calls = Number(u.today_calls ?? 0);
          const tok = Number(u.today_tokens ?? (Number(u.input_tokens ?? 0) + Number(u.output_tokens ?? 0)));
          const cost = Number(u.today_cost ?? 0);
          setAiUsageText(
            tRef.current("dialogs.settings.useAiSettings.usageToday", {
              calls,
              tokens: tok,
              cost: cost.toFixed(3),
            })
          );
        }
      })
      .catch(() => setAiUsageText(""));

  }, [open, initialTab]);

  const applyAiConfig = async () => {
    await apiSend("PATCH", "/api/ai/config", {
      provider: aiProvider,
      protocol: aiProtocol,
      base_url: aiBaseUrl,
      model: aiModel,
      fast_model: aiFastModel,
      models: aiModels,
      api_key: aiApiKey || undefined,
      max_tokens: aiMaxTokens,
      temperature: aiTemp,
      context_window: aiContextWindow,
      timeout: Math.min(300, Math.max(10, Number(aiTimeout) || 60)),
      supports_image: aiSupportsImage,
      allow_lan: aiAllowLan,
      price_in: aiPriceIn,
      price_out: aiPriceOut,
    });
    useShellStore.setState((st) => ({
      eventVersion: { ...st.eventVersion, settings_changed: (st.eventVersion.settings_changed || 0) + 1 },
    }));
    setAiApiKey("");
    setAiDirty(false);
    setAiStatus(t("dialogs.settings.useAiSettings.configSaved"));
    setAiStatusTone("success");
  };

  const handleModelSelect = (nextModel: string) => {
    setAiModel(nextModel);
    setAiDirty(true);
    const cap = inferLocalModelCapabilities(nextModel, aiProvider);
    setAiSupportsImage(cap.supports_image);
    if (cap.context_window > 0 && aiContextWindow === 0) {
      setAiContextWindow(cap.context_window);
    }
  };

  const detectLocal = async () => {
    setAiStatus(t("dialogs.settings.useAiSettings.detectingLocal"));
    setAiStatusTone("success");
    try {
      const res = await apiGet<{
        items: { provider?: string; id?: string; name?: string; base_url?: string; models?: string[] }[];
      }>("/api/ai/detect-local");
      if (res.items && res.items.length > 0) {
        const hit = res.items[0];
        const pid =
          hit.provider ||
          hit.id ||
          (String(hit.name || hit.base_url || "").toLowerCase().includes("lm") || String(hit.base_url || "").includes("1234")
            ? "lmstudio"
            : "ollama");
        setAiProvider(pid);
        setAiProtocol("local_http");
        if (hit.base_url) {
          setAiBaseUrl(hit.base_url);
          setLastPresetUrl(hit.base_url);
        }
        if (hit.models && hit.models.length > 0) {
          setAiModels(hit.models);
          if (!aiModel.trim()) {
            setAiModel(hit.models[0]);
          }
        }
        setAiProviderHint("localDetected");
        setAiStatus(
          t("dialogs.settings.useAiSettings.localDetectedStatus", {
            name: hit.name || (pid === "lmstudio" ? "LM Studio" : "Ollama"),
            count: hit.models?.length ?? 0,
          })
        );
        setAiStatusTone("success");
        setAiDirty(true);
      } else {
        setAiStatus(t("dialogs.settings.useAiSettings.noLocalModels"));
        setAiStatusTone("success");
      }
    } catch (err) {
      setAiStatus(t("dialogs.settings.useAiSettings.probeFailed", { error: String(err) }));
      setAiStatusTone("error");
    }
  };

  const fetchAiModels = async () => {
    setAiFetchingModels(true);
    setAiStatus(t("dialogs.settings.useAiSettings.fetchingModelsStatus"));
    setAiStatusTone("success");
    try {
      let res: { ok?: boolean; models?: string[]; message?: string };
      try {
        res = await apiSend<{ ok?: boolean; models?: string[]; message?: string }>("POST", "/api/ai/models", {
          provider: aiProvider,
          protocol: aiProtocol,
          base_url: aiBaseUrl,
          api_key: aiApiKey || undefined,
          allow_lan: aiAllowLan,
        });
      } catch {
        res = await apiSend<{ ok?: boolean; models?: string[]; message?: string }>("POST", "/api/ai/test", {
          provider: aiProvider,
          base_url: aiBaseUrl,
          model: aiModel,
          api_key: aiApiKey || undefined,
          allow_lan: aiAllowLan,
        });
      }
      const list = res.models || [];
      if (list.length > 0) {
        setAiModels(list);
        if (!aiModel.trim()) {
          setAiModel(list[0]);
          setAiDirty(true);
        }
      }
      setAiStatus(res.message || t("dialogs.settings.useAiSettings.modelsFetched", { count: list.length }));
      setAiStatusTone(res.ok === false ? "error" : "success");
    } catch (err) {
      setAiStatus(t("dialogs.settings.useAiSettings.fetchModelsFailed", { error: String(err) }));
      setAiStatusTone("error");
    } finally {
      setAiFetchingModels(false);
    }
  };

  const testAiConnection = async () => {
    setAiTesting(true);
    setAiStatus(t("dialogs.settings.useAiSettings.testingConnection"));
    setAiStatusTone("success");
    try {
      const res = await apiSend<{ ok: boolean; models?: string[]; message?: string }>("POST", "/api/ai/test", {
        provider: aiProvider,
        protocol: aiProtocol,
        base_url: aiBaseUrl,
        model: aiModel,
        api_key: aiApiKey || undefined,
        allow_lan: aiAllowLan,
      });
      if (res.models && res.models.length > 0 && aiModels.length === 0) {
        setAiModels(res.models);
      }
      setAiStatus(
        res.message ||
          (res.ok
            ? t("dialogs.settings.useAiSettings.connected")
            : t("dialogs.settings.useAiSettings.connectionFailed"))
      );
      setAiStatusTone(res.ok ? "success" : "error");
    } catch (err) {
      setAiStatus(t("dialogs.settings.useAiSettings.testError", { error: String(err) }));
      setAiStatusTone("error");
    } finally {
      setAiTesting(false);
    }
  };

  const togglePromptPreview = async () => {
    const next = !promptPreviewVisible;
    setPromptPreviewVisible(next);
    if (next && !promptPreviewText) {
      try {
        const res = await apiGet<{ system_prompt?: string; prompt?: string; content?: string; text?: string }>(
          "/api/ai/prompt-preview"
        );
        setPromptPreviewText(res.system_prompt || res.prompt || res.content || res.text || "");
      } catch (err) {
        setPromptPreviewText(t("dialogs.settings.useAiSettings.promptLoadFailed", { error: String(err) }));
      }
    }
  };

  const activePreset = aiProviders.find((p) => p.id === aiProvider);

  return {
    aiProviders,
    aiProvider,
    setAiProvider,
    aiProtocol,
    setAiProtocol,
    aiBaseUrl,
    setAiBaseUrl,
    lastPresetUrl,
    setLastPresetUrl,
    aiModel,
    setAiModel,
    aiFastModel,
    setAiFastModel,
    aiModels,
    setAiModels,
    aiApiKey,
    setAiApiKey,
    aiKeyMasked,
    aiMaxTokens,
    setAiMaxTokens,
    aiTemp,
    setAiTemp,
    aiContextWindow,
    setAiContextWindow,
    aiTimeout,
    setAiTimeout,
    aiSupportsImage,
    setAiSupportsImage,
    aiAllowLan,
    setAiAllowLan,
    aiPriceIn,
    setAiPriceIn,
    aiPriceOut,
    setAiPriceOut,
    aiStatus,
    setAiStatus,
    aiStatusTone,
    setAiStatusTone,
    aiProviderHint,
    setAiProviderHint,
    aiFetchingModels,
    aiTesting,
    aiDirty,
    setAiDirty,
    aiUsageText,
    promptPreviewVisible,
    promptPreviewText,
    activePreset,
    applyAiConfig,
    handleModelSelect,
    detectLocal,
    fetchAiModels,
    testAiConnection,
    togglePromptPreview,
  };
}

export type AiSettingsController = ReturnType<typeof useAiSettings>;
