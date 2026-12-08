namespace Eve.Domain;

/// <summary>
/// 舍入只在这一处定义，调用点按游戏规则挑选（架构文档 §4.1）。
/// 中间量不允许舍入，只在规则规定的终点调用（BL-014 的教训）。
/// </summary>
public static class Rounding
{
    /// <summary>按显式小数位与中点策略舍入。</summary>
    /// <param name="value">待舍入值。</param>
    /// <param name="decimals">保留小数位。</param>
    /// <param name="mode">中点策略。</param>
    /// <returns>舍入结果。</returns>
    /// <remarks>
    /// <para>
    /// **默认是 <see cref="MidpointRounding.ToEven"/>（银行家舍入），不是 AwayFromZero。**
    /// </para>
    /// <para>
    /// 这一条曾经写反过：注释写「默认四舍五入远离零，与游戏内显示一致」，
    /// 而 v1 的所有舍入都是 Python 的 <c>round()</c> —— **那个是银行家舍入**。
    /// 两者只在正好落在中点上时不同（<c>0.125</c> → Python 0.12 / AwayFromZero 0.13），
    /// 但黄金向量里专门钉了 6 条中点用例，改成 AwayFromZero 会立刻红。
    /// </para>
    /// <para>
    /// 现在零生产调用点（其他模块都直接写 <c>Math.Round(..., MidpointRounding.ToEven)</c>），
    /// 但它是 public API 且有默认值，下一个调用者不该被错误默认值坑。
    /// </para>
    /// </remarks>
    public static decimal ToDecimals(decimal value, int decimals, MidpointRounding mode = MidpointRounding.ToEven)
        => Math.Round(value, decimals, mode);

    /// <summary>向下取整：材料与产量按游戏口径通常取整到整数。</summary>
    public static decimal FloorToInteger(decimal value) => Math.Floor(value);
}
