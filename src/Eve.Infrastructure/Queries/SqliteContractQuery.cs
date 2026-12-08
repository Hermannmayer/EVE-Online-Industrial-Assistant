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
    public SqliteContractQuery(EveDatabase database) => _database = database;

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
            SELECT contract_id, type, title, price, volume, date_expired, items_fetched_at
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
                ItemsFetched: !reader.IsDBNull(6)));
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

    private sealed record RawContract(
        long ContractId,
        string? Type,
        string? Title,
        double Price,
        double Volume,
        string? DateExpired,
        bool ItemsFetched);
}

