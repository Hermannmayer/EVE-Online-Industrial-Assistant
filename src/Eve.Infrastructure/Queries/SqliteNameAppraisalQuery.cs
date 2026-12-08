using Eve.Application.Queries;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>按物品名估价。</summary>
/// <remarks>
/// <para>
/// 名字 → type_id 的匹配走 <c>ref.item</c> 的**中英文名精确匹配**，
/// 不做模糊搜索：估价是算钱的，模糊匹配会把「三钛合金」和「三钛合金 II」混起来，
/// 那种错用户很难发现。找不到就明确列为「未匹配」。
/// </para>
/// <para>
/// 卖价可信度直接调 <see cref="MarketDepth.SellPriceReliable"/>，不另写阈值。
/// </para>
/// </remarks>
public sealed class SqliteNameAppraisalQuery : INameAppraisalQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteNameAppraisalQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public AppraisalResult Appraise(IEnumerable<(string Name, long Quantity)> items, int regionId)
    {
        ArgumentNullException.ThrowIfNull(items);

        var requested = items.ToList();
        if (requested.Count == 0)
        {
            return new AppraisalResult([], 0, 0, 0, 0, 0);
        }

        var resolved = ResolveTypeIds(requested.Select(item => item.Name));
        var typeIds = resolved.Values.Distinct().ToList();

        var quotes = new Dictionary<int, MarketPriceRow>();
        using (var scope = _database.AcquireReadOnly(DatabaseAlias.Market))
        using (var command = scope.CreateCommand(BuildPriceSql(typeIds.Count)))
        {
            command.Parameters.AddWithValue("$region", regionId);
            for (var i = 0; i < typeIds.Count; i++)
            {
                command.Parameters.AddWithValue($"$p{i}", typeIds[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var typeId = reader.GetInt32(0);
                quotes[typeId] = new MarketPriceRow(
                    typeId,
                    regionId,
                    reader.IsDBNull(1) ? null : reader.GetDouble(1),
                    reader.IsDBNull(2) ? null : reader.GetDouble(2),
                    reader.IsDBNull(3) ? null : reader.GetDouble(3),
                    reader.IsDBNull(4) ? 0 : reader.GetInt64(4),
                    reader.IsDBNull(5) ? 0 : reader.GetInt64(5),
                    null,
                    DateTimeOffset.MinValue);
            }
        }

        var lines = new List<AppraisalLine>(requested.Count);
        double total = 0;
        double unreliableTotal = 0;
        var unreliableCount = 0;
        var matched = 0;

        foreach (var (name, quantity) in requested)
        {
            if (!resolved.TryGetValue(name, out var typeId) || !quotes.TryGetValue(typeId, out var quote))
            {
                lines.Add(new AppraisalLine(name, typeId == 0 ? null : typeId, quantity, null, null, null));
                continue;
            }

            matched++;

            // 卖价可信度：直接用领域层判据。
            var reliable = MarketDepth.SellPriceReliable(
                new MarketSnapshot(quote.SellPrice, quote.BuyPrice, quote.SellVolume, quote.BuyVolume));

            var unitPrice = quote.SellPrice;
            var lineTotal = unitPrice is null ? (double?)null : unitPrice.Value * quantity;

            if (lineTotal is { } value)
            {
                total += value;
                if (reliable == false)
                {
                    unreliableTotal += value;
                    unreliableCount++;
                }
            }

            lines.Add(new AppraisalLine(name, typeId, quantity, unitPrice, lineTotal, reliable));
        }

        return new AppraisalResult(
            lines,
            matched,
            requested.Count - matched,
            total,
            unreliableTotal,
            unreliableCount);
    }

    /// <summary>名字 → type_id（中英文名精确匹配，中文优先）。</summary>
    private Dictionary<string, int> ResolveTypeIds(IEnumerable<string> names)
    {
        var result = new Dictionary<string, int>(StringComparer.Ordinal);
        var wanted = names.Where(name => !string.IsNullOrWhiteSpace(name)).Distinct().ToList();

        if (wanted.Count == 0)
        {
            return result;
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);

        // 分批查，避免 SQLite 的参数个数上限（默认 999）。
        const int Chunk = 500;
        for (var offset = 0; offset < wanted.Count; offset += Chunk)
        {
            var chunk = wanted.Skip(offset).Take(Chunk).ToList();
            var placeholders = string.Join(", ", chunk.Select((_, i) => $"$n{i}"));

            using var command = scope.CreateCommand(
                "SELECT type_id, zh_name, en_name FROM ref.item " +
                $"WHERE zh_name IN ({placeholders}) OR en_name IN ({placeholders})");

            for (var i = 0; i < chunk.Count; i++)
            {
                command.Parameters.AddWithValue($"$n{i}", chunk[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var typeId = reader.GetInt32(0);
                var zh = reader.IsDBNull(1) ? null : reader.GetString(1);
                var en = reader.IsDBNull(2) ? null : reader.GetString(2);

                // 中文优先：用户粘贴的通常是中文名，且同名时中文名更精确。
                if (!string.IsNullOrWhiteSpace(zh) && !result.ContainsKey(zh))
                {
                    result[zh] = typeId;
                }

                if (!string.IsNullOrWhiteSpace(en) && !result.ContainsKey(en))
                {
                    result[en] = typeId;
                }
            }
        }

        return result;
    }

    private static string BuildPriceSql(int count)
    {
        var placeholders = string.Join(", ", Enumerable.Range(0, count).Select(i => $"$p{i}"));
        return
            "SELECT type_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume " +
            "FROM mkt.market_prices " +
            $"WHERE region_id = $region AND type_id IN ({placeholders})";
    }
}
