using Eve.Application.Assets;
using Eve.Application.Esi;
using Eve.Domain.Assets;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Assets;

/// <summary>资产同步实现：调 ESI 拉资产 → 按规则映射 → 事务内写本地库存。</summary>
/// <remarks>
/// <para>
/// **只动 ESI 归属的机库**（名字带 <see cref="EsiHangarNaming.Prefix"/>），
/// 手工创建的机库一行都不碰 —— 用户明确要求数据不错乱，
/// 「同步一次把我手工录的库存清空了」是不可接受的失败模式。
/// </para>
/// </remarks>
public sealed class AssetSyncService : IAssetSyncService
{
    /// <summary>资产端点需要的 scope。</summary>
    private const string AssetsScope = "esi-assets.read_assets.v1";

    private readonly IEsiSession _session;
    private readonly EveDatabase _database;

    /// <summary>创建服务。</summary>
    /// <param name="session">ESI 会话（自动刷新令牌）。</param>
    /// <param name="database">连接工厂。</param>
    public AssetSyncService(IEsiSession session, EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(session);
        ArgumentNullException.ThrowIfNull(database);
        _session = session;
        _database = database;
    }

    /// <inheritdoc />
    public async Task<AssetSyncResult> SyncAsync(
        int characterId,
        CancellationToken cancellationToken = default)
    {
        // 注意：ESI 的资产端点默认返回精简版，要拿到 location_flag 必须带
        // 这个查询参数 —— 少了它 location_flag 全是 null，按 Hangar 过滤会一条都不剩。
        var url = $"characters/{characterId}/assets/?page=1";
        var raw = await _session.GetAsync<List<EsiAssetDto>>(
            characterId, url, AssetsScope, cancellationToken).ConfigureAwait(false)
            ?? [];

        var items = raw
            .Where(dto => dto.TypeId is > 0)
            .Select(dto => new EsiAssetItem(
                dto.ItemId ?? 0,
                dto.TypeId ?? 0,
                dto.Quantity ?? 0,
                dto.LocationId ?? 0,
                dto.LocationFlag,
                dto.IsSingleton ?? false))
            .ToList();

        var grouped = AssetMapper.GroupByLocation(items);

        // 统计跳过原因：用户看到「游戏里有 3 万件，这里怎么少一半」时需要解释。
        var reasons = new Dictionary<string, int>(StringComparer.Ordinal);
        var skipped = 0;
        foreach (var item in items)
        {
            if (AssetMapper.ShouldInclude(item, out var reason))
            {
                continue;
            }

            skipped++;
            var key = reason ?? "未知原因";
            reasons.TryGetValue(key, out var count);
            reasons[key] = count + 1;
        }

        var included = items.Count - skipped;

        using (var scope = _database.Acquire(DatabaseAlias.User))
        using (var transaction = scope.Connection.BeginTransaction())
        {
            foreach (var (locationId, byType) in grouped)
            {
                var hangarId = UpsertEsiHangar(scope, transaction, locationId);

                // 先清空该机库再写：卖了的东西还留在库存里比少几条更糟。
                using (var clear = scope.CreateCommand(
                    "DELETE FROM user.inventory_items WHERE hangar_id = $hangar"))
                {
                    clear.Transaction = transaction;
                    clear.Parameters.AddWithValue("$hangar", hangarId);
                    clear.ExecuteNonQuery();
                }

                foreach (var (typeId, quantity) in byType)
                {
                    using var insert = scope.CreateCommand(
                        "INSERT INTO user.inventory_items (hangar_id, type_id, quantity, cost_price) " +
                        "VALUES ($hangar, $type, $qty, 0)");
                    insert.Transaction = transaction;
                    insert.Parameters.AddWithValue("$hangar", hangarId);
                    insert.Parameters.AddWithValue("$type", typeId);
                    insert.Parameters.AddWithValue("$qty", quantity);
                    insert.ExecuteNonQuery();
                }
            }

            transaction.Commit();

            return new AssetSyncResult(
                characterId,
                items.Count,
                included,
                grouped.Count,
                skipped,
                reasons);
        }
    }

    /// <summary>按位置 id 找或建 ESI 机库，返回其 id。</summary>
    /// <remarks>
    /// 用名字（带前缀 + 位置 id）做匹配键：位置 id 已编码在名字里，跨次同步稳定。
    /// 用户改过名字的话会被当成新机库 —— 这是可接受的（改名等于换了个位置感），
    /// 而反过来「按名字猜」才会把两个不同空间站混在一起。
    /// </remarks>
    private static long UpsertEsiHangar(
        EveConnectionScope scope,
        Microsoft.Data.Sqlite.SqliteTransaction transaction,
        long locationId)
    {
        var name = EsiHangarNaming.ForLocation(locationId);

        using (var find = scope.CreateCommand("SELECT id FROM user.hangars WHERE name = $name"))
        {
            find.Transaction = transaction;
            find.Parameters.AddWithValue("$name", name);
            if (find.ExecuteScalar() is long existing)
            {
                return existing;
            }
        }

        using var insert = scope.CreateCommand(
            "INSERT INTO user.hangars (name, notes) VALUES ($name, $notes); " +
            "SELECT last_insert_rowid();");
        insert.Transaction = transaction;
        insert.Parameters.AddWithValue("$name", name);
        insert.Parameters.AddWithValue("$notes", "由 ESI 资产同步自动创建（位置 " + locationId + "）");

        return Convert.ToInt64(insert.ExecuteScalar(), System.Globalization.CultureInfo.InvariantCulture);
    }

    /// <summary>ESI 资产响应的 DTO。</summary>
    /// <remarks>
    /// 公开是刻意的：反序列化目标类型要能被调用方（含测试与将来的诊断工具）构造，
    /// 否则想验证「这种资产形态会不会被正确过滤」就只能起一个真的 HTTP 服务器。
    /// 字段可空是因为 ESI 在不同 scope 下会省字段，缺字段应当被当成「不知道」而不是 0。
    /// </remarks>
    public sealed record EsiAssetDto(
        long? ItemId,
        int? TypeId,
        long? Quantity,
        long? LocationId,
        string? LocationFlag,
        bool? IsSingleton);
}
