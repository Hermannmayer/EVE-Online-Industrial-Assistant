namespace Eve.Domain.Blueprints;

/// <summary>
/// 蓝图库存同步的纯逻辑：剪贴板属性归一 与 同规格组内的行级配对。
/// 匹配键收敛到 (类型, is_bpo, ME, TE)，流程数降级为行内属性——
/// 否则 BPC 被消耗后 runs 变小就会被判成「另一张图」，走成「删旧行 + 插新行」，
/// 蓝图行的 id、备注、计划绑定全部丢失。无 IO 依赖。
/// </summary>
public static class BlueprintSync
{
    /// <summary>剪贴板第 5 列的「原图」判词；英文客户端用 Original，必须一并接受。</summary>
    private static readonly string[] BpoTexts = ["原图", "原本", "original"];

    /// <summary>同规格组键：类型 + 原图/拷贝 + ME + TE。</summary>
    /// <param name="blueprintTypeId">蓝图类型 ID。</param>
    /// <param name="isBpo">是否原图。</param>
    /// <param name="meLevel">材料效率等级。</param>
    /// <param name="teLevel">时间效率等级。</param>
    /// <returns>可用作字典键的分组键。</returns>
    /// <remarks>**不含流程数**：流程数会被消耗、会被归一，并进键就会让「同一张图改了流程数」变成「另一张图」。纯函数。</remarks>
    public static BlueprintGroupKey GroupKey(int blueprintTypeId, bool isBpo, int meLevel, int teLevel)
        => new(blueprintTypeId, isBpo, meLevel, teLevel);

    /// <summary>剪贴板原始属性 → (isBpo, runs)。</summary>
    /// <param name="isBpoText">剪贴板里的原图/拷贝判词，可为 null。</param>
    /// <param name="runs">剪贴板里的流程数。</param>
    /// <returns>归一后的 (isBpo, runs)。</returns>
    /// <remarks>
    /// 游戏里原图的流程数列就是 -1，所以 runs &lt; 0 同样判为原图。
    /// 原图一律归 runs = 0，让「isBpo ⇒ runs = 0」成为全局不变量，
    /// 「粘贴 → 落库」才是不动点。纯函数，无副作用。
    /// </remarks>
    public static (bool IsBpo, int Runs) NormalizeClipboardAttr(string? isBpoText, int runs)
    {
        var text = (isBpoText ?? string.Empty).Trim().ToLowerInvariant();
        var isBpo = BpoTexts.Any(token => text.Contains(token, StringComparison.Ordinal)) || runs < 0;
        return (isBpo, isBpo ? 0 : Math.Max(runs, 0));
    }

    /// <summary>同一 (类型, is_bpo, ME, TE) 组内的行级同步操作。</summary>
    /// <param name="existingRows">该组现有行。</param>
    /// <param name="clipUnits">同步后该组应有的「每张的流程数」列表，长度即目标张数。</param>
    /// <returns>确定性操作集，按行顺序输出。</returns>
    /// <remarks>
    /// 配对顺序：有备注的行优先保留，其次 id 小者优先。
    /// 容量分配先取「流程数与现有行相同」的份额，使流程数未变时为**零操作**（幂等路径）。
    /// 同一行被分到多个不同流程数时，保 id 给张数最多的那个流程数，其余份额转为新增。
    /// 纯函数，无副作用。
    /// </remarks>
    public static IReadOnlyList<BlueprintSyncOperation> PlanGroupSync(
        IReadOnlyList<BlueprintRowSnapshot> existingRows,
        IReadOnlyList<int> clipUnits)
    {
        ArgumentNullException.ThrowIfNull(existingRows);
        ArgumentNullException.ThrowIfNull(clipUnits);

        var rows = existingRows
            .OrderBy(row => string.IsNullOrWhiteSpace(row.Notes) ? 1 : 0)
            .ThenBy(row => row.Id)
            .ToList();

        var pool = clipUnits.Select(unit => unit).OrderBy(unit => unit).ToList();
        // v1 写的是 int(r.get("quantity") or 1)：0 是 falsy，会被 or 兜底成 1，
        // 所以 quantity=0 的行容量是 1 而不是 0（黄金向量 plan_group_sync#014 抓到过）。
        var caps = rows.Select(row => Math.Max(row.Quantity == 0 ? 1 : row.Quantity, 0)).ToList();
        var assigned = rows.Select(_ => new List<int>()).ToList();

        // 第一轮：流程数相同的份额优先——这是幂等路径，重复粘贴不产生任何写操作。
        for (var i = 0; i < rows.Count; i++)
        {
            var want = rows[i].Runs;
            while (assigned[i].Count < caps[i])
            {
                var index = pool.IndexOf(want);
                if (index < 0)
                {
                    break;
                }

                pool.RemoveAt(index);
                assigned[i].Add(want);
            }
        }

        // 第二轮：仍有余量的行按顺序领走剩余份额（容量用尽的行拿不到）。
        for (var i = 0; i < rows.Count; i++)
        {
            while (assigned[i].Count < caps[i] && pool.Count > 0)
            {
                assigned[i].Add(pool[0]);
                pool.RemoveAt(0);
            }
        }

        var operations = new List<BlueprintSyncOperation>();
        for (var i = 0; i < rows.Count; i++)
        {
            var got = assigned[i];
            var rowId = rows[i].Id;

            if (got.Count == 0)
            {
                operations.Add(BlueprintSyncOperation.Delete(rowId));
                continue;
            }

            var counts = got.GroupBy(unit => unit).ToList();
            int newRuns;
            int newQuantity;
            if (counts.Count == 1)
            {
                newRuns = got[0];
                newQuantity = got.Count;
            }
            else
            {
                // 并列时取流程数小者，保证结果与输入顺序无关。
                var best = counts
                    .OrderByDescending(group => group.Count())
                    .ThenBy(group => group.Key)
                    .First();
                newRuns = best.Key;
                newQuantity = best.Count();
            }

            var oldRuns = rows[i].Runs;
            var oldQuantity = caps[i];
            if (newRuns != oldRuns || newQuantity != oldQuantity)
            {
                operations.Add(BlueprintSyncOperation.Update(rowId, newRuns, newQuantity));
            }

            // 该行容不下的异构份额转为新增。
            var overflow = new List<int>(got);
            for (var k = 0; k < newQuantity; k++)
            {
                overflow.Remove(newRuns);
            }

            foreach (var unit in overflow)
            {
                operations.Add(BlueprintSyncOperation.Insert(unit));
            }
        }

        foreach (var unit in pool)
        {
            operations.Add(BlueprintSyncOperation.Insert(unit));
        }

        return operations;
    }

    /// <summary>把剪贴板张数调整为用户指定的目标张数（全量同步的「最终」列）。</summary>
    /// <param name="clipUnits">剪贴板每张的流程数。</param>
    /// <param name="targetQuantity">目标张数。</param>
    /// <returns>调整后的流程数列表。</returns>
    /// <remarks>
    /// 多则截断（保留靠前的），少则用组内出现最多的流程数补齐；
    /// 剪贴板为空时以 0 补齐——空组补张数属异常输入，取 0 比编造流程数安全。纯函数。
    /// </remarks>
    public static IReadOnlyList<int> TargetUnits(IReadOnlyList<int> clipUnits, int targetQuantity)
    {
        ArgumentNullException.ThrowIfNull(clipUnits);

        var units = clipUnits.ToList();
        var target = Math.Max(targetQuantity, 0);
        if (target <= units.Count)
        {
            return units.Take(target).ToList();
        }

        var fill = units.Count > 0
            ? units.GroupBy(unit => unit).OrderByDescending(group => group.Count()).ThenBy(group => group.Key).First().Key
            : 0;

        var result = new List<int>(units);
        result.AddRange(Enumerable.Repeat(fill, target - units.Count));
        return result;
    }
}

/// <summary>同规格组键：类型 + 原图/拷贝 + ME + TE，**不含流程数**。</summary>
public readonly record struct BlueprintGroupKey(int BlueprintTypeId, bool IsBpo, int MeLevel, int TeLevel);

/// <summary>同步配对用的行快照。</summary>
/// <param name="Id">行主键。</param>
/// <param name="Runs">该行当前的每张流程数。</param>
/// <param name="Quantity">该行代表的张数。</param>
/// <param name="Notes">备注，非空的行优先保留。</param>
public readonly record struct BlueprintRowSnapshot(long Id, int Runs, int Quantity, string? Notes);

/// <summary>一条同步操作。</summary>
/// <param name="Kind">操作类型。</param>
/// <param name="Id">update/delete 针对的行主键；insert 为 0。</param>
/// <param name="Runs">update/insert 的新流程数。</param>
/// <param name="Quantity">update 的新张数。</param>
public readonly record struct BlueprintSyncOperation(BlueprintSyncOperationKind Kind, long Id, int Runs, int Quantity)
{
    /// <summary>原地改（保留 id/notes/绑定）。</summary>
    public static BlueprintSyncOperation Update(long id, int runs, int quantity) => new(BlueprintSyncOperationKind.Update, id, runs, quantity);

    /// <summary>该行容量不再需要。</summary>
    public static BlueprintSyncOperation Delete(long id) => new(BlueprintSyncOperationKind.Delete, id, 0, 0);

    /// <summary>多出的张数。</summary>
    public static BlueprintSyncOperation Insert(int runs) => new(BlueprintSyncOperationKind.Insert, 0, runs, 1);
}

/// <summary>同步操作类型。</summary>
public enum BlueprintSyncOperationKind
{
    /// <summary>原地修改流程数与张数。</summary>
    Update,

    /// <summary>删除该行。</summary>
    Delete,

    /// <summary>新增张数。</summary>
    Insert,
}
