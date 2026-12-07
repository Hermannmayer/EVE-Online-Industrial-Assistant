namespace Eve.Domain.Assets;

/// <summary>ESI 资产条目（只保留同步真正用到的字段）。</summary>
/// <param name="ItemId">该资产条目的唯一 id。</param>
/// <param name="TypeId">物品类型 id。</param>
/// <param name="Quantity">数量；<paramref name="IsSingleton"/> 为 true 时恒为 1。</param>
/// <param name="LocationId">所在位置：NPC 空间站是 station_id，玩家建筑是其他 id。</param>
/// <param name="LocationFlag">位置内的具体仓位标记，如 <c>Hangar</c> / <c>Deliveries</c>。</param>
/// <param name="IsSingleton">是否唯一物品（已装配的舰船/建筑/集装箱本身）。</param>
public readonly record struct EsiAssetItem(
    long ItemId,
    int TypeId,
    long Quantity,
    long LocationId,
    string? LocationFlag,
    bool IsSingleton);

/// <summary>一条资产该归到哪个机库。</summary>
/// <param name="LocationKey">机库的唯一标识键，用位置 id 生成，跨次同步稳定。</param>
/// <param name="SuggestedName">建议的机库显示名。</param>
/// <param name="Include">是否应该同步进库存。</param>
/// <param name="ExcludeReason">不同步的原因（仅 <paramref name="Include"/> 为 false 时有值）。</param>
public readonly record struct AssetLocation(long LocationKey, string SuggestedName, bool Include, string? ExcludeReason);

/// <summary>把 ESI 资产条目映射到本地机库的规则。**纯函数，无 IO**。</summary>
/// <remarks>
/// <para>
/// 这里每个判断都对应一个会导致「数据错乱」的具体情形，逐条说明：
/// </para>
/// <list type="bullet">
/// <item><description>**只收 <c>Hangar</c> 标记**：货舱、机库、无人机舱、货柜内部都各有 flag，
/// 全收会把同一样东西按位置重复计好几次，库存直接虚高。v1 的库存就是「机库里的东西」，
/// 语义上只对应 <c>Hangar</c>。</description></item>
/// <item><description>**排除唯一物品**：已装配的舰船/建筑是 single=1，
/// 它们的「数量」没有库存意义，当成材料会把资产总价值算重。</description></item>
/// <item><description>**排除 <c>Deliveries</c> / <c>CorpDeliveries</c>**：那是合同交付物，
/// 还没到自己手上，算进库存会让可用量虚高、采购建议变得不安全。</description></item>
/// <item><description>**LocationKey 用位置 id**：跨次同步稳定，机库不会因为改名就产生重复行。
/// 用名字做键的话，用户改一次机库名就会多出一个新机库。</description></item>
/// </list>
/// </remarks>
public static class AssetMapper
{
    /// <summary>会计入库存的仓位标记。</summary>
    /// <remarks>
    /// <para>
    /// 个人资产里只有 <c>Hangar</c>：这是「玩家能直接取用的物品」的唯一位置。
    /// </para>
    /// <para>
    /// **军团资产额外有 <c>CorpSAG*</c>**（Corp Security Access Group，军团部分）：
    /// 军团机库被分成 7 个可授权部分，物品按访问组存放。对自建军团做制造的小作坊来说，
    /// 材料就放在这些组里 —— 只认 <c>Hangar</c> 会把军团库存全漏掉，
    /// 那种「明明有料却说缺料」的 bug 极难归因。
    /// </para>
    /// </remarks>
    public const string HangarFlag = "Hangar";

    /// <summary>军团资产里计入库存的仓位标记前缀。</summary>
    /// <remarks>匹配 <c>CorpSAG1</c> … <c>CorpSAG7</c>，以及旧式的 <c>CorpSAG</c>。</remarks>
    public const string CorpHangarFlagPrefix = "CorpSAG";

    /// <summary>判断一条资产是否应计入库存。</summary>
    /// <param name="item">资产条目。</param>
    /// <param name="reason">不计入的原因；计入时为 null。</param>
    /// <returns>是否计入。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool ShouldInclude(EsiAssetItem item, out string? reason)
    {
        if (item.IsSingleton)
        {
            reason = "唯一物品（已装配/建筑），不计入材料库存";
            return false;
        }

        if (!IsHangarFlag(item.LocationFlag))
        {
            reason = $"位置标记为 {item.LocationFlag ?? "(空)"}，不在机库内";
            return false;
        }

        if (item.Quantity <= 0)
        {
            reason = "数量为 0";
            return false;
        }

        reason = null;
        return true;
    }

    /// <summary>判断一个仓位标记是否算「机库内的可取用物品」。</summary>
    /// <param name="flag">ESI 的 location_flag。</param>
    /// <returns>个人 <c>Hangar</c> 或军团 <c>CorpSAG*</c> 时为 true。</returns>
    /// <remarks>
    /// 军团部分（CorpSAG1–7）对自建军团制造是**必须**的：材料就放在这些组里。
    /// 只认 <c>Hangar</c> 会让军团库存整体漏掉，表现为「明明有料却说缺料」。
    /// 纯函数，无副作用。
    /// </remarks>
    public static bool IsHangarFlag(string? flag)
    {
        if (string.IsNullOrWhiteSpace(flag))
        {
            return false;
        }

        return string.Equals(flag, HangarFlag, StringComparison.OrdinalIgnoreCase)
            || flag.StartsWith(CorpHangarFlagPrefix, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>资产归属：个人还是军团。</summary>
    /// <param name="IsCorporation">true 表示军团资产。</param>
    /// <param name="OwnerId">归属 id：个人时是角色 id，军团时是军团 id。</param>
    public readonly record struct AssetOwner(bool IsCorporation, long OwnerId);

    /// <summary>把位置 id 映射成机库标识。</summary>
    /// <param name="locationId">ESI 的位置 id。</param>
    /// <returns>机库标识与建议名。</returns>
    /// <remarks>
    /// <para>
    /// 建议名只是**初次创建时的默认值**。用户之后改名不会影响同步：
    /// 匹配用的是 <see cref="AssetLocation.LocationKey"/>（位置 id），不是名字。
    /// </para>
    /// <para>纯函数，无副作用。</para>
    /// </remarks>
    public static AssetLocation MapLocation(long locationId)
    {
        // NPC 空间站的 id 范围是 60000000–64000000（含）；之外的是玩家建筑/结构。
        const long StationMin = 60_000_000;
        const long StationMax = 64_000_000;

        var isStation = locationId is >= StationMin and < StationMax;
        var name = isStation
            ? $"空间站 {locationId}"
            : $"建筑 {locationId}";

        return new AssetLocation(locationId, name, Include: true, ExcludeReason: null);
    }

    /// <summary>把一批资产按位置聚合成「机库 → 物品」的映射。</summary>
    /// <param name="items">ESI 资产条目。</param>
    /// <returns>位置 id → (类型 id → 数量)。同一位置同类型的多条目会**累加**。</returns>
    /// <remarks>
    /// 累加是必须的：同一个机库里同一样东西可能分成多个条目（拆包来源不同），
    /// 只取最后一条会丢数量。纯函数，无副作用。
    /// </remarks>
    public static IReadOnlyDictionary<long, IReadOnlyDictionary<int, long>> GroupByLocation(
        IEnumerable<EsiAssetItem> items)
    {
        ArgumentNullException.ThrowIfNull(items);

        var grouped = new Dictionary<long, Dictionary<int, long>>();
        foreach (var item in items)
        {
            if (!ShouldInclude(item, out _))
            {
                continue;
            }

            if (!grouped.TryGetValue(item.LocationId, out var byType))
            {
                byType = [];
                grouped[item.LocationId] = byType;
            }

            byType.TryGetValue(item.TypeId, out var existing);
            byType[item.TypeId] = existing + item.Quantity;
        }

        return grouped.ToDictionary(
            pair => pair.Key,
            pair => (IReadOnlyDictionary<int, long>)pair.Value);
    }
}
