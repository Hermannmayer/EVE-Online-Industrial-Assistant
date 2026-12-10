using Eve.Application.Queries;
using Eve.Domain.Contracts;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>合同市场查询（SQLite 实现）。</summary>
/// <remarks>
/// 只读 mkt 库（合同与物品）与 ref 库（类型名）。
/// 判定算术全部委托给 <see cref="ContractAnalysis"/>，本类型只取数与拼装。
/// </remarks>
public sealed class SqliteContractQuery : IContractQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">数据库。</param>
    /// <summary>Logistics service for courier distances; null leaves jumps unknown.</summary>
    private readonly Eve.Application.Logistics.ILogisticsService? _logistics;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    /// <param name="logistics">Jump distance service; null leaves the courier columns empty.</param>
    public SqliteContractQuery(EveDatabase database, Eve.Application.Logistics.ILogisticsService? logistics = null)
    {
        _database = database;
        _logistics = logistics;
    }

    /// <inheritdoc />
    public IReadOnlyList<ContractRow> List(string? contractType, double? minDiff, int limit)
    {
        var capped = Math.Clamp(limit, 1, 5000);

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market, DatabaseAlias.Ref);

        // ① 先取合同（筛选下推到 SQL）
        var contracts = LoadContracts(scope, contractType, capped);

        // ② 取这些合同的物品
        var items = LoadItems(scope, contracts.Select(c => c.ContractId).ToList());

        // ③ 批量取市价（分块防 SQLite 变量上限）
        var typeIds = items.Values.SelectMany(list => list.Select(i => i.TypeId)).Distinct().ToList();
        var prices = LoadPrices(scope, typeIds);

        // ④ 拼装并判定
        var rows = new List<ContractRow>(contracts.Count);
        foreach (var contract in contracts)
        {
            var contractItems = items.TryGetValue(contract.ContractId, out var list) ? list : [];
            var value = ContractAnalysis.MarketValue(contractItems, prices);
            var status = ContractAnalysis.ValueStatus(contractItems.Count > 0, value.PricedItems, value.MissingItems);
            var (diff, percent) = ContractAnalysis.PriceDiff(value.Total, contract.Price);

            // 只有运输合同有「跳数」的概念。物品交换合同的 start/end_location_id
            // 也在同一批列里，但那是「物品放着的地方」，不是要走的路 ——
            // 给它算跳数会让用户以为要看两个空间站之间的距离。
            var isCourier = string.Equals(contract.Type, "courier", StringComparison.Ordinal);
            var (startSystem, endSystem) = isCourier ? ResolveSystems(contract) : (null, null);
            int? jumps = null;
            double? rewardPerJump = null;
            if (startSystem is { } from && endSystem is { } to && _logistics is not null)
            {
                var route = _logistics.ComputeRoute(from, to);
                jumps = route.Jumps;
                rewardPerJump = route.Jumps is > 0 ? contract.Reward / route.Jumps.Value : null;
            }

            rows.Add(new ContractRow(
                ContractId: contract.ContractId,
                Type: contract.Type,
                Title: contract.Title,
                Price: contract.Price,
                MarketValue: value.Total,
                Status: status,
                PricedItems: value.PricedItems,
                MissingItems: value.MissingItems,
                ItemsFetched: contract.ItemsFetched,
                Volume: contract.Volume,
                DateExpired: contract.DateExpired,
                Diff: diff,
                Reward: contract.Reward,
                Collateral: contract.Collateral,
                StartSystemId: startSystem,
                EndSystemId: endSystem,
                Jumps: jumps,
                RewardPerJump: rewardPerJump,
                StartSystemName: SystemNameOf(startSystem),
                EndSystemName: SystemNameOf(endSystem),
                DiffPercent: percent));
        }

        // ⑤ 价差降序。**必须在内存里排**：价差是算出来的，SQL 排不了。
        //    无价差的排最后而不是当 0 —— 当 0 会让「算不出」混进「不赚钱」。
        var filtered = minDiff is null
            ? rows
            : rows.Where(r => r.Diff is not null && r.Diff.Value >= minDiff.Value).ToList();

        return filtered
            .OrderByDescending(r => r.Diff.HasValue)
            .ThenByDescending(r => r.Diff ?? double.MinValue)
            .ToList();
    }

    private static List<RawContract> LoadContracts(EveConnectionScope scope, string? contractType, int limit)
    {
        var sql = """
            SELECT contract_id, type, title, price, volume, date_expired, items_fetched_at,
                   COALESCE(reward, 0), COALESCE(collateral, 0),
                   start_location_id, end_location_id
            FROM mkt.public_contracts
            WHERE ($type IS NULL OR type = $type)
            ORDER BY (items_fetched_at IS NULL) ASC, price DESC
            LIMIT $limit
            """;

        using var command = scope.CreateCommand(sql);
        command.Parameters.AddWithValue("$type", (object?)contractType ?? DBNull.Value);
        command.Parameters.AddWithValue("$limit", limit);

        using var reader = command.ExecuteReader();
        var rows = new List<RawContract>();
        while (reader.Read())
        {
            rows.Add(new RawContract(
                ContractId: reader.GetInt64(0),
                Type: reader.IsDBNull(1) ? null : reader.GetString(1),
                Title: reader.IsDBNull(2) ? null : reader.GetString(2),
                Price: reader.IsDBNull(3) ? 0 : reader.GetDouble(3),
                Volume: reader.IsDBNull(4) ? 0 : reader.GetDouble(4),
                DateExpired: reader.IsDBNull(5) ? null : reader.GetString(5),
                // **items_fetched_at 为空 = 还没拉过，不是「没有物品」**。
                // 两者都会让市价为 0，但结论完全不同：前者是数据不全，后者是真的空。
                ItemsFetched: !reader.IsDBNull(6),
                Reward: reader.IsDBNull(7) ? 0 : reader.GetDouble(7),
                Collateral: reader.IsDBNull(8) ? 0 : reader.GetDouble(8),
                StartLocationId: reader.IsDBNull(9) ? 0 : reader.GetInt64(9),
                EndLocationId: reader.IsDBNull(10) ? 0 : reader.GetInt64(10)));
        }

        return rows;
    }

    private static Dictionary<long, List<ContractItem>> LoadItems(EveConnectionScope scope, List<long> contractIds)
    {
        var result = new Dictionary<long, List<ContractItem>>();
        if (contractIds.Count == 0)
        {
            return result;
        }

        // 分块：SQLite 的变量上限默认 999，一次塞几千个 id 会报 "too many SQL variables"。
        foreach (var chunk in Chunk(contractIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$p" + i));
            using var command = scope.CreateCommand($"""
                SELECT contract_id, type_id, quantity, is_blueprint_copy
                FROM mkt.contract_items
                WHERE contract_id IN ({placeholders})
                """);

            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$p" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var contractId = reader.GetInt64(0);
                if (!result.TryGetValue(contractId, out var list))
                {
                    list = [];
                    result[contractId] = list;
                }

                list.Add(new ContractItem(
                    TypeId: reader.GetInt32(1),
                    Quantity: reader.IsDBNull(2) ? 0 : reader.GetInt64(2),
                    IsBlueprintCopy: !reader.IsDBNull(3) && reader.GetInt32(3) != 0));
            }
        }

        return result;
    }

    private static Dictionary<int, double> LoadPrices(EveConnectionScope scope, List<int> typeIds)
    {
        var result = new Dictionary<int, double>();
        if (typeIds.Count == 0)
        {
            return result;
        }

        foreach (var chunk in Chunk(typeIds, 400))
        {
            var placeholders = string.Join(",", chunk.Select((_, i) => "$t" + i));
            using var command = scope.CreateCommand($"""
                SELECT type_id, sell_price
                FROM mkt.market_prices
                WHERE region_id = 10000002 AND sell_price > 0 AND type_id IN ({placeholders})
                """);

            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue("$t" + i, chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var typeId = reader.GetInt32(0);
                var price = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);

                // 同一物品可能有多行（不同抓取时间）：取最大值，避免旧低价压低估值。
                if (price > 0 && (!result.TryGetValue(typeId, out var existing) || price > existing))
                {
                    result[typeId] = price;
                }
            }
        }

        return result;
    }

    private static IEnumerable<List<T>> Chunk<T>(List<T> source, int size)
    {
        for (var i = 0; i < source.Count; i += size)
        {
            yield return source.GetRange(i, Math.Min(size, source.Count - i));
        }
    }


    /// <summary>Map a courier contract's station endpoints to solar systems.</summary>
    /// <param name="contract">Raw contract.</param>
    /// <returns>Start and end system ids; either is null when the station is unknown.</returns>
    /// <remarks>
    /// The endpoints are **station** ids, not system ids. Player-owned structures are not in
    /// the NPC <c>ref.station</c> table, so 11 of the 92 courier contracts here resolve only
    /// one end. Reporting a distance for those would mean inventing one.
    /// </remarks>
    private (int? Start, int? End) ResolveSystems(RawContract contract)
    {
        var start = SystemOf(contract.StartLocationId);
        var end = SystemOf(contract.EndLocationId);
        return (start, end);
    }

    /// <summary>Solar system a station belongs to.</summary>
    private int? SystemOf(long stationId)
    {
        if (stationId <= 0)
        {
            return null;
        }

        // 缓存：同一批合同大量复用同一批站点（多数终点就是吉他）。
        if (_stationCache.TryGetValue(stationId, out var cached))
        {
            return cached;
        }

        int? system = null;
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
            using var command = scope.CreateCommand(
                "SELECT solar_system_id FROM station WHERE station_id = $id");
            command.Parameters.AddWithValue("$id", stationId);

            var value = command.ExecuteScalar();
            if (value is not null and not DBNull)
            {
                system = Convert.ToInt32(value, System.Globalization.CultureInfo.InvariantCulture);
            }
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            system = null;
        }

        _stationCache[stationId] = system;
        return system;
    }

    private readonly Dictionary<long, int?> _stationCache = [];
    private readonly Dictionary<int, string?> _systemNameCache = [];

    /// <summary>Display name of a solar system; null when unknown.</summary>
    /// <remarks>
    /// Chinese names come from <c>solar_system.solar_system_name</c>, which already holds the
    /// localized text for this machine's SDE. Falling back to the id keeps the column filled
    /// rather than blank, which would look like a data error.
    /// </remarks>
    private string? SystemNameOf(int? systemId)
    {
        if (systemId is not { } id || id <= 0)
        {
            return null;
        }

        if (_systemNameCache.TryGetValue(id, out var cached))
        {
            return cached;
        }

        string? name = null;
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
            using var command = scope.CreateCommand(
                "SELECT solar_system_name FROM solar_system WHERE solar_system_id = $id");
            command.Parameters.AddWithValue("$id", id);

            name = command.ExecuteScalar() as string;
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            name = null;
        }

        _systemNameCache[id] = name;
        return name;
    }
    private sealed record RawContract(
        long ContractId,
        string? Type,
        string? Title,
        double Price,
        double Volume,
        string? DateExpired,
        bool ItemsFetched,
        double Reward,
        double Collateral,
        long StartLocationId,
        long EndLocationId);
}

