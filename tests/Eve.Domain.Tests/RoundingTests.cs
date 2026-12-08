using Eve.Domain;
using Xunit;

namespace Eve.Domain.Tests;

public class RoundingTests
{
    /// <summary>默认必须是银行家舍入（ToEven），与 Python <c>round()</c> 一致。</summary>
    /// <remarks>
    /// <para>
    /// **这个测试曾经锁死过错误行为**：它原来叫
    /// <c>Rounds_half_away_from_zero_by_default</c>，断言 <c>2.345 → 2.35</c>，
    /// 而 v1 用的是 Python <c>round()</c> —— 那是银行家舍入，同样的输入得 <c>2.34</c>。
    /// </para>
    /// <para>
    /// 与 §9 里那几例同一模式：**测试与实现抄自同一个错误来源，互相印证永远是绿的**，
    /// 后人把它改对反而会红。这次改 <see cref="Rounding.ToDecimals"/> 的默认值时，
    /// 它立刻失败了 —— 正是「测试阻止修复」的证据。
    /// </para>
    /// <para>
    /// 中点行为：<c>2.345 → 2.34</c>（4 是偶数）、<c>2.355 → 2.36</c>（5 进位到偶数）、
    /// <c>-2.345 → -2.34</c>（对称，不是远离零）。
    /// </para>
    /// </remarks>
    [Fact]
    public void Rounds_half_to_even_by_default()
    {
        // 4 是偶数 → 留给 2.34，不进位（这正是 AwayFromZero 会给出的 2.35 的反例）
        Assert.Equal(2.34m, Rounding.ToDecimals(2.345m, 2));

        // 5 是奇数 → 进位到偶数 2.36
        Assert.Equal(2.36m, Rounding.ToDecimals(2.355m, 2));

        // 负数对称：-2.34（不是 -2.35）
        Assert.Equal(-2.34m, Rounding.ToDecimals(-2.345m, 2));

        // 明确传 AwayFromZero 时仍按请求执行 —— 策略是调用方的选择，只是默认值不该是它
        Assert.Equal(2.35m, Rounding.ToDecimals(2.345m, 2, MidpointRounding.AwayFromZero));
    }

    [Fact]
    public void FloorToInteger_drops_fraction()
    {
        Assert.Equal(2m, Rounding.FloorToInteger(2.99m));
        Assert.Equal(-3m, Rounding.FloorToInteger(-2.01m));
    }
}
