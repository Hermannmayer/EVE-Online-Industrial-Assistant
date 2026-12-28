/** 工业制造页 20 列树形表的展开、排序、选择、列宽偏好与右键菜单状态。 */

import { useEffect, useMemo, useRef, useState } from "react";
import type React from "react";
import { COMPACT_COL_INDICES, COMPACT_COL_WIDTHS, PLAN_COLUMNS, TABLE_MODE_KEY, TABLE_PREF_KEY, WIDE_COL_ORDER } from "../constants";
import { buildChildCounts, buildVisibleRows, isReadyStatus, readTablePrefs } from "../helpers";
import type {
  EditingCell,
  ExtendedPlanRow,
  HeaderMenuState,
  PlanColumnDef,
  RowMenuState,
  TableMode,
} from "../types";

export function useIndustryTable(plans: ExtendedPlanRow[], onRowSelected: (planId: number) => void) {
  const [expandedGroups, setExpandedGroups] = useState<Set<number>>(new Set());
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [anchorRowId, setAnchorRowId] = useState<number | null>(null);
  const [sortCol, setSortCol] = useState<number>(-1);
  const [sortAsc, setSortAsc] = useState<boolean>(true);
  const [colWidths, setColWidths] = useState<Record<number, number>>(() => readTablePrefs().widths);
  const [hiddenCols, setHiddenCols] = useState<Set<number>>(() => new Set(readTablePrefs().hidden));
  const [editingCell, setEditingCell] = useState<EditingCell | null>(null);
  const [rowMenu, setRowMenu] = useState<RowMenuState | null>(null);
  const [headerMenu, setHeaderMenu] = useState<HeaderMenuState | null>(null);
  const resizeStateRef = useRef<{ col: number; startX: number; startW: number } | null>(null);
  const [tableMode, setTableMode] = useState<TableMode>(() => {
    try {
      const saved = window.localStorage.getItem(TABLE_MODE_KEY);
      if (saved === "full" || saved === "compact" || saved === "auto") return saved;
      return "auto";
    } catch {
      return "auto";
    }
  });
  const [containerWidth, setContainerWidth] = useState<number>(0);

  const childCounts = useMemo(() => buildChildCounts(plans), [plans]);

  const allExpandableGroupIds = useMemo(() => {
    const ids = Object.keys(childCounts.byGroup).map(Number);
    if (childCounts.shared > 0) ids.push(-1);
    return ids;
  }, [childCounts]);

  const hasExpandedAny = allExpandableGroupIds.some((gid) => expandedGroups.has(gid));

  const toggleGroupCollapse = (gid: number) => {
    setExpandedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(gid)) next.delete(gid);
      else next.add(gid);
      return next;
    });
  };

  const toggleExpandAllGroups = () => {
    if (hasExpandedAny) {
      setExpandedGroups(new Set());
    } else {
      setExpandedGroups(new Set(allExpandableGroupIds));
    }
  };

  const visibleRows = useMemo(
    () => buildVisibleRows(plans, expandedGroups, sortCol, sortAsc),
    [plans, expandedGroups, sortCol, sortAsc]
  );

  const readyPlans = useMemo(() => plans.filter((p) => !p._synthetic && isReadyStatus(p.status)), [plans]);

  const openContextMenu = (e: React.MouseEvent, row: ExtendedPlanRow) => {
    e.preventDefault();
    const rowId = row._synthetic ? -999999 : row.id;
    let targets: ExtendedPlanRow[];
    if (row._synthetic) {
      targets = [row];
    } else if (selectedIds.has(rowId)) {
      targets = visibleRows.filter((r) => !r._synthetic && selectedIds.has(r.id));
    } else {
      setSelectedIds(new Set([rowId]));
      setAnchorRowId(rowId);
      targets = [row];
    }
    setHeaderMenu(null);
    setRowMenu({ x: e.clientX, y: e.clientY, row, targets });
  };

  const handleRowSelect = (e: React.MouseEvent, row: ExtendedPlanRow) => {
    if (row._synthetic) return;
    const id = row.id;
    onRowSelected(id);
    if (e.shiftKey && anchorRowId !== null) {
      const idxA = visibleRows.findIndex((r) => !r._synthetic && r.id === anchorRowId);
      const idxB = visibleRows.findIndex((r) => !r._synthetic && r.id === id);
      if (idxA >= 0 && idxB >= 0) {
        const [lo, hi] = idxA < idxB ? [idxA, idxB] : [idxB, idxA];
        const rangeIds = new Set(visibleRows.slice(lo, hi + 1).filter((r) => !r._synthetic).map((r) => r.id));
        setSelectedIds(rangeIds);
        return;
      }
    }
    if (e.ctrlKey || e.metaKey) {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
      setAnchorRowId(id);
      return;
    }
    setSelectedIds(new Set([id]));
    setAnchorRowId(id);
  };

  const visibleColumns = useMemo(() => {
    if (tableMode === "compact") {
      return PLAN_COLUMNS.filter((c) => COMPACT_COL_INDICES.has(c.index));
    }
    if (tableMode === "full") {
      return PLAN_COLUMNS.filter((c) => !hiddenCols.has(c.index));
    }
    const allowed = new Set<number>(COMPACT_COL_INDICES);
    if (containerWidth > 0) {
      let used = Array.from(COMPACT_COL_INDICES).reduce(
        (sum, idx) => sum + (colWidths[idx] ?? COMPACT_COL_WIDTHS[idx] ?? PLAN_COLUMNS[idx]!.defaultWidth),
        0
      );
      for (const wideIdx of WIDE_COL_ORDER) {
        if (hiddenCols.has(wideIdx)) continue;
        const w = colWidths[wideIdx] ?? PLAN_COLUMNS[wideIdx]!.defaultWidth;
        if (used + w <= containerWidth) {
          allowed.add(wideIdx);
          used += w;
        }
      }
    }
    return PLAN_COLUMNS.filter((c) => allowed.has(c.index) && !hiddenCols.has(c.index));
  }, [tableMode, hiddenCols, containerWidth, colWidths]);

  const effectiveTableMinWidth = useMemo(
    () =>
      visibleColumns.reduce((sum, col) => {
        const w =
          tableMode === "full"
            ? (colWidths[col.index] ?? col.defaultWidth)
            : (colWidths[col.index] ?? COMPACT_COL_WIDTHS[col.index] ?? col.defaultWidth);
        return sum + w;
      }, 0),
    [visibleColumns, tableMode, colWidths]
  );

  const toggleSort = (col: PlanColumnDef) => {
    if (!col.sortable) return;
    if (sortCol === col.index) {
      setSortAsc((v) => !v);
    } else {
      setSortCol(col.index);
      setSortAsc(!col.numeric);
    }
  };

  const openHeaderMenu = (e: React.MouseEvent) => {
    e.preventDefault();
    setRowMenu(null);
    setHeaderMenu({ x: e.clientX, y: e.clientY });
  };

  const startResize = (col: PlanColumnDef, e: React.MouseEvent, width: number) => {
    e.stopPropagation();
    e.preventDefault();
    resizeStateRef.current = { col: col.index, startX: e.clientX, startW: width };
  };

  const startCellEdit = (planId: number, col: number, value: string) => {
    setEditingCell({ planId, col, value });
  };

  const changeCellEdit = (value: string) => {
    if (!editingCell) return;
    setEditingCell({ ...editingCell, value });
  };

  const cancelCellEdit = () => {
    setEditingCell(null);
  };

  const toggleHiddenColumn = (index: number) => {
    setHiddenCols((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  };

  // 全局关闭右键菜单
  useEffect(() => {
    if (!rowMenu && !headerMenu) return;
    const closeAll = () => {
      setRowMenu(null);
      setHeaderMenu(null);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeAll();
    };
    window.addEventListener("mousedown", closeAll);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("mousedown", closeAll);
      window.removeEventListener("keydown", onKey);
    };
  }, [rowMenu, headerMenu]);

  // 列宽拖拽监听
  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      const st = resizeStateRef.current;
      if (!st) return;
      const meta = PLAN_COLUMNS[st.col];
      const next = Math.max(meta.minWidth, st.startW + (e.clientX - st.startX));
      setColWidths((prev) => ({ ...prev, [st.col]: Math.round(next) }));
    };
    const onUp = () => {
      resizeStateRef.current = null;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, []);

  // 持久化列宽与显隐
  useEffect(() => {
    try {
      window.localStorage.setItem(
        TABLE_PREF_KEY,
        JSON.stringify({ widths: colWidths, hidden: Array.from(hiddenCols) })
      );
    } catch {
      // 忽略存储配额限制
    }
  }, [colWidths, hiddenCols]);

  useEffect(() => {
    try {
      window.localStorage.setItem(TABLE_MODE_KEY, tableMode);
    } catch {
      // ignore storage errors
    }
  }, [tableMode]);

  return {
    tableMode,
    setTableMode,
    containerWidth,
    setContainerWidth,
    expandedGroups,
    setExpandedGroups,
    selectedIds,
    setSelectedIds,
    sortCol,
    sortAsc,
    colWidths,
    hiddenCols,
    toggleHiddenColumn,
    editingCell,
    rowMenu,
    setRowMenu,
    headerMenu,
    setHeaderMenu,
    childCounts,
    allExpandableGroupIds,
    hasExpandedAny,
    toggleGroupCollapse,
    toggleExpandAllGroups,
    visibleRows,
    readyPlans,
    openContextMenu,
    handleRowSelect,
    visibleColumns,
    effectiveTableMinWidth,
    toggleSort,
    openHeaderMenu,
    startResize,
    startCellEdit,
    changeCellEdit,
    cancelCellEdit,
  };
}
