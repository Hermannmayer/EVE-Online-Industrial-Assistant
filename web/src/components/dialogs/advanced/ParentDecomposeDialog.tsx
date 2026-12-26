/** 父级 BOM 拆解排产弹窗。 */
import React, { useEffect, useRef, useState } from "react";
import { apiGet, apiSend, fmtNum } from "../../../lib/api";
import { RhineButton, RhineInput } from "../../ui/RhineControls";
import { RhineDialog } from "../../ui/RhineDialog";
import type { SimplePlanRow } from "./shared";
interface BomMat {
  type_id: number;
  name?: string;
  zh_name?: string;
  quantity?: number;
  qty?: number;
  jita_sell?: number;
}

export const ParentDecomposeDialog: React.FC<{
  open: boolean;
  plan: SimplePlanRow | null;
  onOpenChange: (o: boolean) => void;
  onCreated: () => void;
  onError: (msg: string) => void;
}> = ({ open, plan, onOpenChange, onCreated, onError }) => {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [materials, setMaterials] = useState<BomMat[]>([]);
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [me, setMe] = useState(10);
  const [te, setTe] = useState(20);

  const onErrorRef = useRef(onError);
  onErrorRef.current = onError;

  useEffect(() => {
    if (!open || !plan?.product_type_id) return;
    setLoading(true);
    void apiGet<{ bom_materials?: BomMat[] }>(`/api/query/item/${plan.product_type_id}`)
      .then((res) => {
        const mats = Array.isArray(res.bom_materials) ? res.bom_materials : [];
        setMaterials(mats);
        const init: Record<number, boolean> = {};
        mats.forEach((m) => {
          init[m.type_id] = true;
        });
        setChecked(init);
      })
      .catch((e) => onErrorRef.current(String(e)))
      .finally(() => setLoading(false));
  }, [open, plan?.product_type_id]);

  const parentRuns = Math.max(1, Number(plan?.runs ?? 1));
  const selectedMats = materials.filter((m) => checked[m.type_id]);

  const handleDecompose = async () => {
    if (!plan || selectedMats.length === 0) return;
    setSaving(true);
    try {
      for (const m of selectedMats) {
        const unitQty = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
        await apiSend("POST", "/api/industry/plans", {
          product_type_id: m.type_id,
          product_name: m.zh_name || m.name || String(m.type_id),
          activity: "manufacturing",
          runs: unitQty * parentRuns,
          parallels: 1,
          me_level: me,
          te_level: te,
          char_name: plan.executor ?? "",
          facility: plan.facility ?? "",
          notes: `由 #${plan.id} ${plan.product_name ?? ""} 拆解`,
        });
      }
      onCreated();
      onOpenChange(false);
    } catch (err) {
      onError(String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <RhineDialog
      open={open}
      onOpenChange={onOpenChange}
      title="父级 BOM 拆解排产"
      subtitle={plan ? `${plan.product_name ?? ""} × ${parentRuns} 流程` : ""}
      width={700}
      footer={
        <>
          <RhineButton onClick={() => onOpenChange(false)}>取消</RhineButton>
          <RhineButton variant="primary" disabled={saving || selectedMats.length === 0} onClick={() => void handleDecompose()}>
            {saving ? "生成中..." : `生成 ${selectedMats.length} 条子制造计划`}
          </RhineButton>
        </>
      }
    >
      <div className="space-y-3 text-[12px]">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <span className="text-[var(--text-secondary)]">勾选需要自产的子组件，将按父计划总流程数自动换算子制造流程：</span>
          <div className="flex items-center gap-2">
            <RhineInput label="子计划 ME" type="number" min={0} max={10} value={me} onChange={(e) => setMe(Number(e.target.value) || 0)} className="w-24" />
            <RhineInput label="子计划 TE" type="number" min={0} max={20} value={te} onChange={(e) => setTe(Number(e.target.value) || 0)} className="w-24" />
          </div>
        </div>
        {loading ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">正在读取蓝图 BOM 结构...</div>
        ) : materials.length === 0 ? (
          <div className="py-10 text-center text-[var(--text-secondary)]">当前产物无底层制造 BOM 材料记录</div>
        ) : (
          <div className="max-h-[52vh] overflow-auto border border-[var(--border)] rounded-[2px]">
            <table className="w-full text-left border-collapse text-[12px]">
              <thead className="bg-[var(--bg-surface)] text-[var(--text-secondary)] border-b border-[var(--border)]">
                <tr>
                  <th className="px-2 py-1.5 w-8">选</th>
                  <th className="px-2 py-1.5">组件名称</th>
                  <th className="px-2 py-1.5 text-right">单流程用量</th>
                  <th className="px-2 py-1.5 text-right">总需求量</th>
                </tr>
              </thead>
              <tbody>
                {materials.map((m) => {
                  const unitQty = Math.max(1, Number(m.quantity ?? m.qty ?? 1));
                  return (
                    <tr key={m.type_id} className="border-b border-[var(--border)]/40 hover:bg-[var(--bg-hover)]/40">
                      <td className="px-2 py-1.5">
                        <input
                          type="checkbox"
                          checked={!!checked[m.type_id]}
                          onChange={(e) => setChecked((prev) => ({ ...prev, [m.type_id]: e.target.checked }))}
                          className="accent-[var(--primary)]"
                        />
                      </td>
                      <td className="px-2 py-1.5 text-[var(--text-bright)]">
                        {m.zh_name || m.name || `#${m.type_id}`}
                        <span className="ml-1.5 text-[10px] font-mono text-[var(--text-secondary)]">#{m.type_id}</span>
                      </td>
                      <td className="px-2 py-1.5 text-right font-mono">{fmtNum(unitQty)}</td>
                      <td className="px-2 py-1.5 text-right font-mono text-[var(--primary)]">{fmtNum(unitQty * parentRuns)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </RhineDialog>
  );
};
