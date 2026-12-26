"""AI 未配置或调用失败时的确定性本地规则研判兜底。"""

from __future__ import annotations

from typing import Any

from .grounding import _ground_brief_cards


def _build_fallback_market_brief(
    snap: dict[str, Any],
    prev_cards: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[dict[str, Any]]]:
    """未配置 AI 密钥或调用失败时的确定性本地研判（只使用快照里的真实数据）。"""
    from services.infra.ui_text import text as t

    summary: list[str] = []
    cards: list[dict[str, Any]] = []

    chains = [c for c in (snap.get("chains") or []) if isinstance(c, dict)]
    scored_chains = []
    for c in chains:
        sp = c.get("spread_7d")
        if isinstance(sp, (int, float)):
            scored_chains.append((float(sp), c))
    scored_chains.sort(key=lambda x: x[0], reverse=True)

    if scored_chains:
        best_sp, best_c = scored_chains[0]
        best_name = best_c.get("name") or best_c.get("key")
        summary.append(
            t(
                f"近 7 日毛利剪刀差最强产业链：{best_name}（{best_sp:+.1f}pp）",
                f"Strongest 7-day margin spread chain: {best_name} ({best_sp:+.1f}pp)",
            )
        )
        if best_sp >= 0.5:
            mv = (best_c.get("top_movers") or [{}])[0]
            cards.append(
                {
                    "category": t("制造机会", "Manufacturing opportunity"),
                    "categoryToken": "ACCENT_GREEN",
                    "direction": "long",
                    "title": t(
                        f"{best_name} 毛利扩张",
                        f"{best_name}: margin expansion",
                    ),
                    "reason": t(
                        f"7日剪刀差 {best_sp:+.1f}pp，成品端相对原料走强。",
                        f"7-day spread {best_sp:+.1f}pp; finished goods strengthened versus materials.",
                    ),
                    "evidence": t(
                        f"成品 {best_c.get('product_chg_7d', '—')} / 原料 {best_c.get('cost_chg_7d', '—')}",
                        f"Product {best_c.get('product_chg_7d', '—')} / materials {best_c.get('cost_chg_7d', '—')}",
                    ),
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": t("查看产业链与代表物品", "View chain and representative items"),
                    "expectedRoiPct": round(max(0.0, best_sp), 2),
                    "horizon": "7d",
                    "confidence": 65,
                    "riskLevel": "med",
                }
            )
        worst_sp, worst_c = scored_chains[-1]
        if worst_sp <= -0.5:
            mv = (worst_c.get("top_movers") or [{}])[0]
            worst_name = worst_c.get("name") or worst_c.get("key")
            cards.append(
                {
                    "category": t("成本风险", "Cost risk"),
                    "categoryToken": "ACCENT_RED",
                    "direction": "short",
                    "title": t(f"{worst_name} 成本承压", f"{worst_name}: cost pressure"),
                    "reason": t(
                        f"7日剪刀差 {worst_sp:+.1f}pp，原料涨速快于成品或成品走弱。",
                        f"7-day spread {worst_sp:+.1f}pp; materials rose faster than products or products weakened.",
                    ),
                    "evidence": t(
                        f"成品 {worst_c.get('product_chg_7d', '—')} / 原料 {worst_c.get('cost_chg_7d', '—')}",
                        f"Product {worst_c.get('product_chg_7d', '—')} / materials {worst_c.get('cost_chg_7d', '—')}",
                    ),
                    "typeId": int(mv.get("typeId") or 0),
                    "itemName": str(mv.get("name") or ""),
                    "actionHint": t("复核排产利润", "Review production profit"),
                    "expectedRoiPct": round(abs(worst_sp), 2),
                    "horizon": "7d",
                    "confidence": 60,
                    "riskLevel": "high" if worst_sp <= -3.0 else "med",
                }
            )

    alerts = [a for a in (snap.get("alerts") or []) if isinstance(a, dict)]
    if alerts:
        top_alert = alerts[0]
        chg_v = top_alert.get("chg_pct")
        chg_txt = f"{float(chg_v):+.1f}%" if isinstance(chg_v, (int, float)) else "—"
        alert_name = top_alert.get("name") or "—"
        summary.append(
            t(
                f"受影响制造计划/机库物料共 {len(alerts)} 项，首位：{alert_name}（{chg_txt}）",
                f"{len(alerts)} manufacturing plan/hangar materials affected; top: {alert_name} ({chg_txt})",
            )
        )
        cards.append(
            {
                "category": t("库存/计划预警", "Inventory/plan alert"),
                "categoryToken": "ACCENT_YELLOW",
                "direction": "short" if isinstance(chg_v, (int, float)) and chg_v >= 5.0 else "neutral",
                "title": t(
                    f"{top_alert.get('name') or '物料异动'} 波动提醒",
                    f"{top_alert.get('name') or 'Material movement'}: volatility alert",
                ),
                "reason": t(
                    f"近期价格变化 {chg_txt}，涉及来源：{top_alert.get('source') or '产线/机库'}。",
                    f"Recent price change {chg_txt}; source: {top_alert.get('source') or 'plans/hangar'}.",
                ),
                "evidence": t(
                    f"估算影响 {top_alert.get('impact_isk') or '—'}",
                    f"Estimated impact {top_alert.get('impact_isk') or '—'}",
                ),
                "typeId": int(top_alert.get("typeId") or 0),
                "itemName": str(top_alert.get("name") or ""),
                "actionHint": t("打开物品详情核对挂单", "Open item details to check orders"),
                "horizon": "7d",
                "confidence": 60,
                "riskLevel": "med",
            }
        )

    baro = snap.get("barometer") or {}
    farm_net = baro.get("skill_farm_monthly_net")
    if isinstance(farm_net, (int, float)):
        summary.append(
            t(
                f"技能农场月净盈亏约 {farm_net / 1e6:+.1f}M ISK（参考 500 PLEX 月卡口径）",
                f"Skill farm monthly net P/L about {farm_net / 1e6:+.1f}M ISK (based on 500 PLEX/month)",
            )
        )
        cards.append(
            {
                "category": t("PLEX / 脑浆", "PLEX / injectors"),
                "categoryToken": "ACCENT_CYAN" if farm_net >= 0 else "ACCENT_ORANGE",
                "direction": "arb" if farm_net >= 0 else "neutral",
                "title": t("技能农场收益监控", "Skill farm profit monitor"),
                "reason": t(
                    "按当前 PLEX 与注入器/提取器价格估算。",
                    "Estimated from current PLEX, injector, and extractor prices.",
                ),
                "evidence": t(
                    f"月净盈亏 {farm_net / 1e6:+.1f}M ISK",
                    f"Monthly net P/L {farm_net / 1e6:+.1f}M ISK",
                ),
                "typeId": 0,
                "itemName": "",
                "actionHint": t("前往 PLEX / 脑浆页查看明细", "Open the PLEX / injectors page for details"),
                "horizon": "30d",
                "confidence": 70,
                "riskLevel": "low" if farm_net >= 0 else "med",
            }
        )

    lp_top = [r for r in (snap.get("lp_top") or []) if isinstance(r, dict)]
    if lp_top:
        best_lp = lp_top[0]
        rate_v = best_lp.get("isk_per_lp")
        rate_txt = f"{float(rate_v):,.0f} ISK/LP" if isinstance(rate_v, (int, float)) else "—"
        lp_corp = best_lp.get("corp_name") or "—"
        lp_name = best_lp.get("name") or "—"
        summary.append(
            t(
                f"LP 兑换榜首：{lp_corp} · {lp_name}（{rate_txt}）",
                f"Top LP exchange: {lp_corp} · {lp_name} ({rate_txt})",
            )
        )
        cards.append(
            {
                "category": t("LP 兑换", "LP exchange"),
                "categoryToken": "ACCENT_PURPLE",
                "direction": "arb",
                "title": t(
                    f"{best_lp.get('name') or '高汇率物品'} 兑换机会",
                    f"{best_lp.get('name') or 'High-rate item'}: exchange opportunity",
                ),
                "reason": t(
                    f"{best_lp.get('corp_name') or ''} 汇率领先。",
                    f"{best_lp.get('corp_name') or ''} leads on exchange rate.",
                ),
                "evidence": rate_txt,
                "typeId": int(best_lp.get("typeId") or 0),
                "itemName": str(best_lp.get("name") or ""),
                "actionHint": t("前往 LP 商店核实流动性", "Open the LP store to check liquidity"),
                "horizon": "7d",
                "confidence": 65,
                "riskLevel": "low",
            }
        )

    if not summary:
        summary.append(
            t(
                "当前本地市场快照数据较少，请先同步价格与产业链后再生成研判。",
                "Local market snapshot data is limited; sync prices and chains before generating a brief.",
            )
        )
    return summary[:5], _ground_brief_cards(cards[:6], snapshot=snap, prev_cards=prev_cards)
