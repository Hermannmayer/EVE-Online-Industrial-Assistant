/** 市场脉搏单品详情抽屉的状态、请求与图表行为。 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type * as echarts from "echarts";
import { apiGet, fmtIsk } from "../../../lib/api";
import { copyToClipboard } from "../../../lib/desktop";
import { useShellStore } from "../../../stores/useShellStore";
import type { AnchorLine, ItemDetailPayload, PulseDetailDrawerProps } from "../types/pulse";
import { buildPulseDetailOption } from "../components/pulse/pulseChartOptions";
import { formatMultibuyClean, verdictMeta } from "../components/pulse/pulseFormat";

/** 提供单品详情抽屉的加载、图表切换、全屏与复制/提问行为。 */
export const usePulseDetailDrawer = ({
  open,
  typeId,
  name,
  regionId,
  initialDays = 90,
  onClose,
  onAskAi,
}: Pick<PulseDetailDrawerProps, "open" | "typeId" | "name" | "regionId" | "initialDays" | "onClose" | "onAskAi">) => {
  const { t } = useTranslation();
  const pushToast = useShellStore((s) => s.pushToast);
  const storeAskAi = useShellStore((s) => s.askAi);
  const addAiContextPill = useShellStore((s) => s.addAiContextPill);

  const [days, setDays] = useState(initialDays);
  const [chartType, setChartType] = useState<"band" | "candle">("band");
  const [fullscreen, setFullscreen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<ItemDetailPayload | null>(null);
  const closeTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (open) setDays(initialDays);
  }, [open, initialDays]);

  useEffect(() => {
    if (!open || !typeId) return;
    let cancelled = false;
    setData(null);
    setLoading(true);
    void apiGet<ItemDetailPayload>(
      `/api/pulse/item/${typeId}/detail?region_id=${regionId}&days=${days}`
    )
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setData(null);
          pushToast(t("monitor.pulse.loadItemDetailFailed"), String(err), "error");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, typeId, regionId, days, pushToast, t]);

  useEffect(() => {
    if (!open) {
      if (closeTimerRef.current) window.clearTimeout(closeTimerRef.current);
      setFullscreen(false);
      return;
    }
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        if (fullscreen) setFullscreen(false);
        else onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, fullscreen, onClose]);

  const effectiveRefs = useMemo<AnchorLine[]>(() => {
    if (!data) return [];
    return data.ref_lines?.length ? data.ref_lines : data.anchors || [];
  }, [data]);

  const chartOption = useMemo<echarts.EChartsOption>(
    () => buildPulseDetailOption(data, chartType, effectiveRefs, t),
    [data, chartType, effectiveRefs, t]
  );

  const displayName = data?.name || name || `Type #${typeId}`;
  const advice = data?.advice;
  const vMeta = verdictMeta(advice?.verdict, t);

  const handleCopyMultibuy = async () => {
    const raw = data?.multibuy_text || `${displayName} 1`;
    const cleaned = raw
      .split(/\r?\n/)
      .map((line) => {
        const t = line.trim();
        if (!t) return "";
        const m = t.match(/^(.*?)(\s+\d+)$/);
        if (m) return `${m[1].replace(/\*+$/g, "").trim()}${m[2]}`;
        return formatMultibuyClean(t, 1);
      })
      .filter(Boolean)
      .join("\n");
    if (!cleaned) return;
    await copyToClipboard(cleaned);
    pushToast(t("monitor.common.copiedMultibuy"), cleaned, "success");
  };

  const handleAskAi = () => {
    const prompt = t("monitor.pulse.aiPromptDeepItem", {
      name: displayName,
      typeId,
      sell: fmtIsk(data?.latest_sell_price, 2),
      buy: fmtIsk(data?.latest_buy_price, 2),
      buyAdvice: advice?.buyAdvice || "—",
      sellAdvice: advice?.sellAdvice || "—",
    });
    const pills = [{ id: `item:${typeId}`, label: displayName, type: "item" }];
    if (onAskAi) {
      onAskAi(prompt, pills);
    } else {
      for (const p of pills) addAiContextPill(p);
      storeAskAi(prompt);
    }
  };

  const toggleFullscreen = () => setFullscreen((v) => !v);

  return {
    days,
    setDays,
    chartType,
    setChartType,
    fullscreen,
    toggleFullscreen,
    loading,
    data,
    effectiveRefs,
    chartOption,
    displayName,
    advice,
    vMeta,
    handleCopyMultibuy,
    handleAskAi,
  };
};
