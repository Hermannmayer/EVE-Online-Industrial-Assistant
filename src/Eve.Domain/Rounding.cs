namespace Eve.Domain;

/// <summary>
/// 舍入只在这一处定义，调用点按游戏规则挑选（架构文档 §4.1）。
/// 中间量不允许舍入，只在规则规定的终点调用（BL-014 的教训）。
/// </summary>
public static class Rounding
{
    /// <summary>按显式小数位与中点策略舍入；默认「四舍五入远离零」，与游戏内显示一致。</summary>
    public static decimal ToDecimals(decimal value, int decimals, MidpointRounding mode = MidpointRounding.AwayFromZero)
        => Math.Round(value, decimals, mode);

    /// <summary>向下取整：材料与产量按游戏口径通常取整到整数。</summary>
    public static decimal FloorToInteger(decimal value) => Math.Floor(value);
}
