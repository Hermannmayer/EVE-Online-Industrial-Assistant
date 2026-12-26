/**
 * 可制造物品浏览器的三个弹窗：制造核算明细、制造材料明细、加入制造列表。
 */

import { fmtNum } from "../../../lib/api";
import { RhineButton } from "../../../components/ui/RhineControls";
import { RhineDialog } from "../../../components/ui/RhineDialog";
import { formatBreakdownText } from "./mfgModel";
import type { MfgAddPlanTarget, MfgMaterialsTarget, MfgRow } from "./types";

export interface MfgBreakdownDialogProps {
  target: MfgRow | null;
  onClose: () => void;
}

/** 展示单行制造核算明细文本。 */
export function MfgBreakdownDialog({ target, onClose }: MfgBreakdownDialogProps) {
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title="制造核算明细"
      subtitle={target ? target.zh_name || target.en_name : ""}
      width={420}
      footer={
        <RhineButton variant="primary" onClick={onClose}>
          关闭
        </RhineButton>
      }
    >
      {target && (
        <pre className="text-[12px] font-mono whitespace-pre-wrap leading-relaxed text-[var(--text-primary)] bg-[var(--bg-surface)] p-3 border border-[var(--border)] rounded-[2px]">
          {formatBreakdownText(target)}
        </pre>
      )}
    </RhineDialog>
  );
}

export interface MfgMaterialsDialogProps {
  target: MfgMaterialsTarget | null;
  bpMe: number;
  hub: string;
  onClose: () => void;
}

/** 展示物品制造材料清单（加载态 / 空态 / 四列表格）。 */
export function MfgMaterialsDialog({ target, bpMe, hub, onClose }: MfgMaterialsDialogProps) {
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title="制造材料明细"
      subtitle={target ? `${target.row.zh_name || target.row.en_name} (ME${bpMe} · ${hub})` : ""}
      width={620}
      footer={
        <RhineButton variant="primary" onClick={onClose}>
          关闭
        </RhineButton>
      }
    >
      {target?.loading ? (
        <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">正在加载材料明细...</div>
      ) : !target?.mats.length ? (
        <div className="py-8 text-center text-[12px] text-[var(--text-secondary)]">该物品无制造材料数据</div>
      ) : (
        <table className="w-full text-[12px] border-collapse">
          <thead className="bg-[var(--bg-surface-light)] text-[var(--text-secondary)] text-[11px]">
            <tr>
              <th className="p-1.5 text-left">材料</th>
              <th className="p-1.5 text-right">数量</th>
              <th className="p-1.5 text-right">卖价小计</th>
              <th className="p-1.5 text-right">买价小计</th>
            </tr>
          </thead>
          <tbody>
            {target.mats.map((m) => (
              <tr key={m.type_id} className="border-t border-[var(--border)]/40">
                <td className="p-1.5">{m.name}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.quantity, 0)}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.sell_total, 2)}</td>
                <td className="p-1.5 text-right tabular-nums">{fmtNum(m.buy_total, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </RhineDialog>
  );
}

export interface MfgAddPlanDialogProps {
  target: MfgAddPlanTarget | null;
  onChange: (target: MfgAddPlanTarget) => void;
  onClose: () => void;
  onSubmit: () => void;
}

/** 配置流程数、并发线数与 ME/TE 后提交制造计划。 */
export function MfgAddPlanDialog({ target, onChange, onClose, onSubmit }: MfgAddPlanDialogProps) {
  return (
    <RhineDialog
      open={Boolean(target)}
      onOpenChange={(o) => {
        if (!o) onClose();
      }}
      title="加入制造列表"
      subtitle={target ? target.row.zh_name || target.row.en_name : ""}
      width={420}
      footer={
        <>
          <RhineButton onClick={onClose}>取消</RhineButton>
          <RhineButton variant="primary" onClick={onSubmit}>
            确认加入
          </RhineButton>
        </>
      }
    >
      {target && (
        <div className="grid grid-cols-2 gap-3 text-[12px]">
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">流程数 (Runs)</span>
            <input
              type="number"
              min={1}
              value={target.runs}
              onChange={(e) => onChange({ ...target, runs: Math.max(1, Number(e.target.value) || 1) })}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">并发线数 (Parallels)</span>
            <input
              type="number"
              min={1}
              value={target.parallels}
              onChange={(e) => onChange({ ...target, parallels: Math.max(1, Number(e.target.value) || 1) })}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">蓝图 ME (0-10)</span>
            <input
              type="number"
              min={0}
              max={10}
              value={target.me}
              onChange={(e) => onChange({ ...target, me: Math.max(0, Math.min(10, Number(e.target.value) || 0)) })}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-[var(--text-secondary)]">蓝图 TE (0-20)</span>
            <input
              type="number"
              min={0}
              max={20}
              value={target.te}
              onChange={(e) => onChange({ ...target, te: Math.max(0, Math.min(20, Number(e.target.value) || 0)) })}
              className="bg-[var(--bg-surface-light)] border border-[var(--border)] rounded-[2px] px-2 py-1"
            />
          </label>
        </div>
      )}
    </RhineDialog>
  );
}
