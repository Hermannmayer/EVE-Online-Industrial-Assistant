/**
 * 主壳层左侧导航栏：Logo 返回首页仪表盘、主导航项、折叠按钮与机库/人物/系统快捷入口。
 */

import React from "react";
import { motion } from "motion/react";
import { useTranslation } from "react-i18next";
import { NAV_ITEMS, type NavKey } from "../../theme/tokens";
import { RhineIcon } from "../ui/RhineIcon";

interface AppShellSidebarProps {
  navCollapsed: boolean;
  navWidth: number;
  isPlate: boolean;
  logoSrc: string;
  reticleColor: string;
  activeNav: NavKey;
  aiAlertBadge: number;
  onLogoHoverChange: (hovered: boolean) => void;
  onLogoClick: () => void;
  onSelectNav: (key: NavKey) => void;
  onPrefetchNav?: (key: NavKey) => void;
  onToggleNavCollapsed: () => void;
  onOpenHangar: () => void;
  onOpenChar: () => void;
  onOpenSystem: () => void;
}

export const AppShellSidebar: React.FC<AppShellSidebarProps> = ({
  navCollapsed,
  navWidth,
  isPlate,
  logoSrc,
  reticleColor,
  activeNav,
  aiAlertBadge,
  onLogoHoverChange,
  onLogoClick,
  onSelectNav,
  onPrefetchNav,
  onToggleNavCollapsed,
  onOpenHangar,
  onOpenChar,
  onOpenSystem,
}) => {
  const { t } = useTranslation();
  return (
  <motion.aside
    animate={{ width: navWidth }}
    transition={{ duration: 0.15, ease: "easeOut" }}
    className="shrink-0 flex flex-col bg-[var(--bg-surface)]/90 overflow-hidden"
  >
    {/* Logo 区（cell 呼吸径向光晕 + 四角 7px L 准星 / plate 切角铭牌 + 左侧 3×22 主色竖条） */}
    <button
      type="button"
      onClick={onLogoClick}
      onMouseEnter={() => onLogoHoverChange(true)}
      onMouseLeave={() => onLogoHoverChange(false)}
      title={t("shell.returnDashboard")}
      style={{ width: navCollapsed ? 44 : 132, height: navCollapsed ? 38 : 44 }}
      className="relative mx-auto mt-3 mb-3 flex items-center justify-center shrink-0 cursor-pointer bg-transparent border-0 p-0"
    >
      {isPlate ? (
        <>
          <svg
            className="absolute inset-0 w-full h-full pointer-events-none"
            viewBox={navCollapsed ? "0 0 44 38" : "0 0 132 44"}
            preserveAspectRatio="none"
          >
            <path
              d={
                navCollapsed
                  ? "M6 1 L43 1 L43 31 L37 37 L1 37 L1 6 Z"
                  : "M8 1 L131 1 L131 35 L123 43 L1 43 L1 8 Z"
              }
              fill="color-mix(in srgb, var(--bg-surface-light) 76%, transparent)"
              stroke="color-mix(in srgb, var(--primary) 52%, transparent)"
              strokeWidth="1"
            />
          </svg>
          <span
            className="absolute left-[3px] top-1/2 -translate-y-1/2 w-[3px] bg-[var(--primary)] pointer-events-none"
            style={{ height: navCollapsed ? 18 : 22 }}
          />
        </>
      ) : (
        <span className="absolute inset-0 pointer-events-none">
          <span
            className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full"
            style={{
              width: navCollapsed ? 36 : 86,
              height: navCollapsed ? 28 : 40,
              background:
                "radial-gradient(ellipse at center, color-mix(in srgb, var(--primary) 22%, transparent) 0%, transparent 72%)",
              animation: "rhine-pulse-slow 4.4s ease-in-out infinite",
            }}
          />
          <span
            className="absolute top-0 w-[7px] h-[1px] transition-colors"
            style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute top-0 w-[1px] h-[7px] transition-colors"
            style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute top-0 w-[7px] h-[1px] transition-colors"
            style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute top-0 w-[1px] h-[7px] transition-colors"
            style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute bottom-0 w-[7px] h-[1px] transition-colors"
            style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute bottom-0 w-[1px] h-[7px] transition-colors"
            style={{ left: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute bottom-0 w-[7px] h-[1px] transition-colors"
            style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
          <span
            className="absolute bottom-0 w-[1px] h-[7px] transition-colors"
            style={{ right: navCollapsed ? 2 : 12, backgroundColor: reticleColor }}
          />
        </span>
      )}
      <img
        src={logoSrc}
        alt="Logo"
        className="relative z-10 object-contain"
        style={{
          maxHeight: navCollapsed ? 24 : 36,
          maxWidth: navCollapsed ? 32 : 114,
        }}
      />
    </button>

    {/* 7 个主导航项（图标常驻各自强调色 + 选中指示条恒为主色） */}
    <nav data-tour-id="tour-sidebar-nav" className="flex-1 flex flex-col gap-0 px-1 overflow-y-auto">
      {NAV_ITEMS.map((item) => {
        const active = activeNav === item.key;
        return (
          <button
            key={item.key}
            type="button"
            data-nav-key={item.key}
            data-tour-id={item.key === "industry" ? "tour-primary-entry" : undefined}
            onClick={() => onSelectNav(item.key)}
            onMouseEnter={() => onPrefetchNav?.(item.key)}
            onFocus={() => onPrefetchNav?.(item.key)}
            title={navCollapsed ? t(`nav.${item.key}`) : undefined}
            style={{
              height: "max(28px, calc(var(--fs-base) + 16px))",
              fontSize: "var(--fs-base)",
              paddingLeft: navCollapsed ? 16 : 8,
              paddingRight: navCollapsed ? 8 : 6,
              borderColor: active
                ? "color-mix(in srgb, var(--primary) 42%, transparent)"
                : "transparent",
            }}
            className={`relative flex items-center gap-2 rounded-[2px] border cursor-pointer transition-colors ${
              active
                ? "bg-[var(--row-selected-bg)] text-[var(--text-bright)] font-semibold"
                : "text-[var(--text-secondary)] hover:bg-[var(--row-hover-bg)] hover:text-[var(--text-primary)]"
            }`}
          >
            {active && (
              <motion.span
                layoutId="nav-active-bar"
                transition={{ type: "spring", stiffness: 420, damping: 28 }}
                className="absolute left-0 top-1/2 -translate-y-1/2 w-[3px] h-4 rounded-[1px] bg-[var(--primary)]"
              />
            )}
            <RhineIcon name={item.icon} size={16} color={item.accentVar} />
            {!navCollapsed && (
              <span className="truncate flex-1 text-left" title={t(`nav.${item.key}`)}>
                {t(`nav.${item.key}`)}
              </span>
            )}
            {!navCollapsed && item.key === "watchlist" && aiAlertBadge > 0 && (
              <span
                style={{ fontSize: "var(--fs-xs)" }}
                className="px-1 rounded-full bg-[var(--accent-red)] text-white"
              >
                {aiAlertBadge}
              </span>
            )}
          </button>
        );
      })}
    </nav>

    {/* 折叠按钮与底部 3 个快捷入口（移除上方多余分割线，18px 图标 + 详细 tooltip） */}
    <div className="px-1.5 pb-1 shrink-0">
      <button
        type="button"
        onClick={onToggleNavCollapsed}
        title={navCollapsed ? t("shell.expandTitle") : t("shell.collapseTitle")}
        style={{ fontSize: "var(--fs-sm)", height: "max(24px, calc(var(--fs-sm) + 13px))" }}
        className="w-full mb-1 flex items-center justify-center text-[var(--text-secondary)] hover:bg-[var(--row-hover-bg)] hover:text-[var(--text-bright)] rounded-[2px] cursor-pointer transition-colors"
      >
        <span>{navCollapsed ? t("shell.expandSidebar") : t("shell.collapseSidebar")}</span>
      </button>
      {!navCollapsed && (
        <div className="flex items-center justify-center gap-0.5 h-[50px]">
          <button
            type="button"
            data-testid="sidebar-btn-hangar"
            title={t("shell.hangarSettings")}
            onClick={onOpenHangar}
            style={{ fontSize: "var(--fs-xs)" }}
            className="w-[46px] h-[46px] overflow-hidden flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
          >
            <RhineIcon name="warehouse" size={18} />
            <span className="max-w-full truncate">{t("shell.hangarShort")}</span>
          </button>
          <button
            type="button"
            data-testid="sidebar-btn-char"
            title={t("shell.charSettings")}
            onClick={onOpenChar}
            style={{ fontSize: "var(--fs-xs)" }}
            className="w-[46px] h-[46px] overflow-hidden flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
          >
            <RhineIcon name="user" size={18} />
            <span className="max-w-full truncate">{t("shell.charShort")}</span>
          </button>
          <button
            type="button"
            data-testid="sidebar-btn-system"
            title={t("shell.systemSettings")}
            onClick={onOpenSystem}
            style={{ fontSize: "var(--fs-xs)" }}
            className="w-[46px] h-[46px] overflow-hidden flex flex-col items-center justify-center gap-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] rounded-[2px] cursor-pointer transition-colors"
          >
            <RhineIcon name="gear-six" size={18} />
            <span className="max-w-full truncate">{t("shell.systemShort")}</span>
          </button>
        </div>
      )}
    </div>
  </motion.aside>
  );
};
