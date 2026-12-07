namespace Eve.Domain.Market;

/// <summary>
/// 历史行情保留策略。**这是 v1 的 BL-017 缺陷的正解**。
/// </summary>
/// <remarks>
/// <para>
/// v1 声明了 <c>HISTORY_KEEP_DAYS = 180</c>，但裁剪写在 <c>_save_histories</c> 里，
/// 只对**本轮抓到的那些 (type_id, region_id)** 执行 <c>DELETE ... WHERE date &lt; cutoff</c>。
/// 后果：一旦某个物品从抓取列表里消失（改关注列表、市场下架、抓取范围调整），
/// 它的历史就再也不会被裁剪 —— 库一路攒，实测已有 8,871 组超过 180 天、
/// 最长 425 行、总行数 371 万。这不是「保留窗口该设多少」的问题，
/// 而是「裁剪根本没覆盖全库」的实现缺陷。
/// </para>
/// <para>
/// v2 的做法：裁剪与插入解耦。<see cref="CutoffDateFor"/> 给出统一的截止日，
/// 由存储层按**全库**执行一次范围删除，与「本轮抓了什么」无关。
/// </para>
/// </remarks>
public static class HistoryRetention
{
    /// <summary>默认保留天数。沿用 v1 声明的 180，但这次是真的会生效。</summary>
    public const int DefaultKeepDays = 180;

    /// <summary>允许的最小保留天数。</summary>
    /// <remarks>低于 90 天会让 90 天粒度图表没有可画的数据。</remarks>
    public const int MinimumKeepDays = 90;

    /// <summary>允许的最大保留天数。</summary>
    /// <remarks>超过两年对交易决策没有增量价值，却会让库无限变大。</remarks>
    public const int MaximumKeepDays = 730;

    /// <summary>把用户/配置给的保留天数夹到合理区间。</summary>
    /// <param name="keepDays">期望的保留天数。</param>
    /// <returns>夹到 [90, 730] 之后的值；默认 180。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static int ClampKeepDays(int keepDays)
        => keepDays <= 0 ? DefaultKeepDays : Math.Clamp(keepDays, MinimumKeepDays, MaximumKeepDays);

    /// <summary>算出裁剪截止日（含当天之前都算旧数据）。</summary>
    /// <param name="now">当前时刻（由调用方注入，Domain 不读系统时钟）。</param>
    /// <param name="keepDays">保留天数。</param>
    /// <returns>格式为 <c>yyyy-MM-dd</c> 的截止日字符串，与库里的 <c>date</c> 列同格式。</returns>
    /// <remarks>
    /// 用 UTC 日期而不是本地日期：库里的历史行情是按 UTC 交易日落的，
    /// 用本地时区会在跨日边界上多保留/少保留一天。<c>date &lt; cutoff</c> 是严格小于，
    /// 即截止日当天本身保留。纯函数，无副作用。
    /// </remarks>
    public static string CutoffDateFor(DateTimeOffset now, int keepDays)
        => now.UtcDateTime.Date.AddDays(-ClampKeepDays(keepDays)).ToString("yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture);

    /// <summary>全库范围的裁剪语句。</summary>
    /// <remarks>
    /// 注意**没有** <c>WHERE type_id = ?</c>：刻意做成全库一次清，
    /// 这样「不再抓取的物品」的历史也会被裁掉。这是与 v1 的关键差异。
    /// </remarks>
    public const string PruneAllSql = "DELETE FROM mkt.price_history WHERE date < $cutoff";
}
