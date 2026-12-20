/**
 * 人物设置与机库设置弹窗（由侧栏底部快捷入口打开）。
 */

import React, { useEffect, useState } from "react";
import { RhineDialog } from "../ui/RhineDialog";
import { RhineButton, RhineInput, RhineSearchField } from "../ui/RhineControls";
import { useShellStore } from "../../stores/useShellStore";
import { apiGet, apiSend } from "../../lib/api";

export const CharSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "char-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [names, setNames] = useState<string[]>([]);
  const [data, setData] = useState<Record<string, Record<string, unknown>>>({});
  const [selected, setSelected] = useState<string>("");

  useEffect(() => {
    if (!open) return;
    void apiGet<{ names: string[]; data: Record<string, Record<string, unknown>> }>("/api/system/characters").then((res) => {
      setNames(res.names || []);
      setData(res.data || {});
      if (res.names?.[0]) setSelected(res.names[0]);
    });
  }, [open]);

  const currentChar = selected ? data[selected] : null;

  const saveAll = async () => {
    await apiSend("PUT", "/api/system/characters", { data });
    pushToast("人物设置", "角色配置已保存并广播刷新", "success");
    closeDialog();
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="人物设置"
      subtitle="CHARACTER CONFIGURATION"
      width={720}
      height={520}
      footer={
        <>
          <RhineButton onClick={closeDialog}>取消</RhineButton>
          <RhineButton variant="primary" onClick={() => void saveAll()}>保存配置</RhineButton>
        </>
      }
    >
      <div className="flex h-full gap-4">
        <div className="w-44 shrink-0 border-r border-[var(--border)] pr-3 flex flex-col gap-1">
          {names.length === 0 ? (
            <div className="text-[12px] text-[var(--text-secondary)]">暂无角色</div>
          ) : (
            names.map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => setSelected(n)}
                className={`text-left px-2.5 py-1.5 text-[12px] rounded-[2px] border cursor-pointer ${
                  selected === n ? "bg-[var(--row-selected-bg)] border-[var(--primary)]/50 text-[var(--text-bright)]" : "border-transparent hover:bg-[var(--bg-hover)]"
                }`}
              >
                {n}
              </button>
            ))
          )}
        </div>
        <div className="flex-1 overflow-auto text-[12px] space-y-3">
          {currentChar ? (
            <>
              <div className="text-[13px] font-semibold text-[var(--text-bright)]">{selected}</div>
              <pre className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] text-[11px] overflow-auto max-h-[340px] selectable">
                {JSON.stringify(currentChar, null, 2)}
              </pre>
            </>
          ) : (
            <div className="text-[var(--text-secondary)]">请选择一个角色查看与配置</div>
          )}
        </div>
      </div>
    </RhineDialog>
  );
};

interface HangarRow {
  id: number;
  name: string;
  system_id?: number | null;
  facility_tax?: number;
}

export const HangarSettingsDialog: React.FC = () => {
  const open = useShellStore((s) => s.activeDialog === "hangar-settings");
  const closeDialog = useShellStore((s) => s.closeDialog);
  const pushToast = useShellStore((s) => s.pushToast);

  const [hangars, setHangars] = useState<HangarRow[]>([]);
  const [newName, setNewName] = useState("");
  const [sysQuery, setSysQuery] = useState("");
  const [systems, setSystems] = useState<{ solar_system_id: number; name: string; security: number }[]>([]);
  const [selectedSysId, setSelectedSysId] = useState<number | null>(null);

  const reload = () => {
    void apiGet<{ hangars: HangarRow[] }>("/api/system/hangars").then((res) => setHangars(res.hangars || []));
  };

  useEffect(() => {
    if (open) reload();
  }, [open]);

  return (
    <RhineDialog
      open={open}
      onOpenChange={(v) => !v && closeDialog()}
      title="机库设置"
      subtitle="HANGAR & FACILITY CONFIG"
      width={720}
      height={520}
      footer={<RhineButton onClick={closeDialog}>关闭</RhineButton>}
    >
      <div className="space-y-4 text-[12px]">
        <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-2">
          <div className="font-semibold text-[var(--text-bright)]">新增机库</div>
          <div className="flex flex-wrap items-center gap-2">
            <RhineInput placeholder="机库名称" value={newName} onChange={(e) => setNewName(e.target.value)} />
            <RhineSearchField
              placeholder="搜索星系..."
              value={sysQuery}
              onChange={setSysQuery}
              onDebouncedChange={async (q) => {
                if (!q.trim()) {
                  setSystems([]);
                  return;
                }
                const list = await apiGet<{ solar_system_id: number; name: string; security: number }[]>(
                  `/api/system/search/systems?q=${encodeURIComponent(q)}&limit=10`
                );
                setSystems(list || []);
              }}
              className="w-44"
            />
            <RhineButton
              variant="primary"
              onClick={async () => {
                if (!newName.trim()) return;
                await apiSend("POST", "/api/system/hangars", { name: newName.trim(), system_id: selectedSysId });
                setNewName("");
                setSelectedSysId(null);
                pushToast("机库设置", "已新增机库", "success");
                reload();
              }}
            >
              添加
            </RhineButton>
          </div>
          {systems.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {systems.map((s) => (
                <button
                  key={s.solar_system_id}
                  type="button"
                  onClick={() => {
                    setSelectedSysId(s.solar_system_id);
                    setSysQuery(s.name);
                    setSystems([]);
                  }}
                  className="px-2 py-0.5 text-[11px] bg-[var(--bg-surface-light)] border border-[var(--border)] hover:border-[var(--primary)] cursor-pointer"
                >
                  {s.name} ({s.security?.toFixed(2)})
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="p-3 bg-[var(--bg-surface)] border border-[var(--border)] rounded-[2px] space-y-1.5">
          <div className="font-semibold text-[var(--text-bright)]">现有机库 ({hangars.length})</div>
          {hangars.length === 0 ? (
            <div className="text-[var(--text-secondary)]">暂无机库配置</div>
          ) : (
            hangars.map((h) => (
              <div key={h.id} className="flex items-center justify-between py-1.5 border-b border-[var(--border)]/40 last:border-b-0">
                <span>{h.name}</span>
                <RhineButton
                  size="compact"
                  variant="danger"
                  onClick={async () => {
                    await apiSend("DELETE", `/api/system/hangars/${h.id}`);
                    pushToast("机库设置", `已删除机库 ${h.name}`, "info");
                    reload();
                  }}
                >
                  删除
                </RhineButton>
              </div>
            ))
          )}
        </div>
      </div>
    </RhineDialog>
  );
};
