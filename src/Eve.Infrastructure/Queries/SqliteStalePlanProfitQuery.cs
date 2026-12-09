using Eve.Application.Queries;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>Stale-profit detection (SQLite).</summary>
/// <remarks>Reads user and mkt; writes nothing.</remarks>
public sealed class SqliteStalePlanProfitQuery : IStalePlanProfitQuery
{
    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    public SqliteStalePlanProfitQuery(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public IReadOnlyList<StalePlanProfit> ListDrifted(int regionId = 10000002, double minDriftPercent = 20)
    {
        using var scope = _database.AcquireReadOnly(
            DatabaseAlias.User, DatabaseAlias.Market, DatabaseAlias.Blueprint);

        // One round trip: the plan side is small and joining in SQLite beats an N+1 loop
        // of per-plan price lookups.
        // production_plans.product_type_id means different things per activity: a
        // manufacturing plan stores the product id, an invention plan stores the
        // **blueprint** id (26389, whose product is 26388). Pricing the raw column
        // therefore finds no quote for every invention plan and reports "no price,
        // cannot judge" -- while its profit figure is very much real.
        using var command = scope.CreateCommand("""
            SELECT p.id, p.product_name, p.profit, p.material_cost, p.runs, p.created_at,
                   q.sell_price, p.activity
            FROM user.production_plans p
            LEFT JOIN bp.blueprint_products bp
              ON bp.blueprint_type_id = p.product_type_id
             AND bp.activity = 'manufacturing'
            LEFT JOIN mkt.market_prices q
              ON q.type_id = COALESCE(bp.product_type_id, p.product_type_id)
             AND q.region_id = $region
            ORDER BY p.id
            """);
        command.Parameters.AddWithValue("$region", regionId);

        using var reader = command.ExecuteReader();
        var results = new List<StalePlanProfit>();
        while (reader.Read())
        {
            var planId = reader.GetInt64(0);
            var name = reader.IsDBNull(1) ? $"#{planId}" : reader.GetString(1);
            var storedProfit = reader.IsDBNull(2) ? 0 : reader.GetDouble(2);
            var materialCost = reader.IsDBNull(3) ? 0 : reader.GetDouble(3);
            var runs = reader.IsDBNull(4) ? 1 : Math.Max(1, reader.GetInt32(4));
            var createdAt = reader.IsDBNull(5) ? null : reader.GetString(5);

            var activity = reader.IsDBNull(7) ? null : reader.GetString(7);

            // Only manufacturing has a deterministic output that can be repriced as
            // "sell_price x runs - material_cost". An invention run yields a blueprint
            // with a success rate, so its revenue is probabilistic and the same formula
            // produces a meaningless number (it reads as a negative "price").
            if (!string.Equals(activity, "manufacturing", StringComparison.OrdinalIgnoreCase))
            {
                results.Add(new StalePlanProfit(
                    planId, name, storedProfit, null, null, null, null, createdAt,
                    "非制造计划（发明/拷贝/研究），收益取决于成功率，不做市价重算"));
                continue;
            }

            if (reader.IsDBNull(6))
            {
                // No current quote: the plan cannot be judged, so it is reported with a
                // null profit rather than being silently omitted. A plan missing from the
                // list would look "fine".
                results.Add(new StalePlanProfit(
                    planId, name, storedProfit, null, null, null, null, createdAt,
                    "该产物在当前枢纽没有卖单报价"));
                continue;
            }

            var currentPrice = reader.GetDouble(6);
            var currentProfit = (currentPrice * runs) - materialCost;

            // The price the stored numbers imply, for the "then vs now" display. Guarded
            // against a zero run count, which would otherwise divide by zero.
            var storedPrice = runs > 0 ? (storedProfit + materialCost) / runs : (double?)null;

            double? drift = null;
            if (storedProfit != 0)
            {
                drift = (currentProfit - storedProfit) / Math.Abs(storedProfit) * 100.0;
            }

            if (drift is not null && Math.Abs(drift.Value) < minDriftPercent)
            {
                continue;
            }

            results.Add(new StalePlanProfit(
                planId,
                name,
                storedProfit,
                currentProfit,
                drift,
                storedPrice,
                currentPrice,
                createdAt));
        }

        return results
            .OrderByDescending(r => Math.Abs(r.DriftPercent ?? 0))
            .ToList();
    }
}