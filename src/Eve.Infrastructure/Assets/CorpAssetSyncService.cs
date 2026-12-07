using Eve.Application.Assets;
using Eve.Application.Esi;
using Eve.Domain.Assets;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Assets;

/// <summary>军团资产同步：拉军团资产 → 同一套映射规则 → 写「军团·」前缀的机库。</summary>
/// <remarks>
/// <para>
/// 映射规则与个人资产**完全共用** <see cref="AssetMapper"/>：
/// 军团资产同样有 <c>CorpSAG1–7</c> 这些仓位标记、同样有 single=1 的建筑，
/// 各写一份规则必然出现「个人算对了军团算错了」。
/// </para>
/// <para>
/// **权限不足要给明确提示**：403 时说「角色在军团内没有查看资产的权限」，
/// 而不是静默返回 0 条 —— 后者会让用户以为军团真的没东西。
/// </para>
/// </remarks>
public sealed class CorpAssetSyncService : ICorpAssetSyncService
{
    private const string CorpAssetsScope = "esi-assets.read_corporation_assets.v1";

    private readonly IEsiSession _session;
    private readonly EveDatabase _database;

    /// <summary>创建服务。</summary>
    /// <param name="session">ESI 会话（自动刷新令牌）。</param>
    /// <param name="database">连接工厂。</param>
    public CorpAssetSyncService(IEsiSession session, EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(session);
        ArgumentNullException.ThrowIfNull(database);
        _session = session;
        _database = database;
    }

    /// <inheritdoc />
    public async Task<AssetSyncResult> SyncAsync(
        long corporationId,
        int actingCharacterId,
        CancellationToken cancellationToken = default)
    {
        var url = $"corporations/{corporationId}/assets/?page=1";
        var raw = await _session.GetAsync<List<AssetSyncService.EsiAssetDto>>(
            actingCharacterId, url, CorpAssetsScope, cancellationToken).ConfigureAwait(false)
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

        using (var scope = _database.Acquire(DatabaseAlias.User))
        using (var transaction = scope.Connection.BeginTransaction())
        {
            foreach (var (locationId, byType) in grouped)
            {
                var name = CorpHangarNaming.ForLocation(corporationId, locationId);
                var hangarId = UpsertHangar(
                    scope, transaction, name, $"由军团资产同步自动创建（军团 {corporationId}，位置 {locationId}）");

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
                actingCharacterId,
                items.Count,
                items.Count - skipped,
                grouped.Count,
                skipped,
                reasons);
        }
    }

    /// <summary>按名字找或建机库。</summary>
    private static long UpsertHangar(
        EveConnectionScope scope,
        Microsoft.Data.Sqlite.SqliteTransaction transaction,
        string name,
        string notes)
    {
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
        insert.Parameters.AddWithValue("$notes", notes);

        return Convert.ToInt64(insert.ExecuteScalar(), System.Globalization.CultureInfo.InvariantCulture);
    }
}
