using Eve.Domain.Market;
using Eve.Application.Queries;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>Cross-hub price comparison (SQLite).</summary>
public sealed class SqliteHubPriceQuery : IHubPriceQuery
{
    private readonly EveDatabase _database;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    public SqliteHubPriceQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public HubPriceComparison Compare(int typeId)
    {
        var rows = new List<HubPriceRow>();

        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
            using var command = scope.CreateCommand(
                "SELECT region_id, buy_price, sell_price, buy_volume, sell_volume " +
                "FROM mkt.market_prices WHERE type_id = $type");
            command.Parameters.AddWithValue("$type", typeId);

            var found = new Dictionary<int, Eve.Domain.Market.MarketSnapshot>();
            using (var reader = command.ExecuteReader())
            {
                while (reader.Read())
                {
                    var regionId = reader.GetInt32(0);
                    found[regionId] = new Eve.Domain.Market.MarketSnapshot(
                        SellPrice: reader.IsDBNull(2) ? null : reader.GetDouble(2),
                        BuyPrice: reader.IsDBNull(1) ? null : reader.GetDouble(1),
                        SellVolume: reader.IsDBNull(4) ? null : reader.GetDouble(4),
                        BuyVolume: reader.IsDBNull(3) ? null : reader.GetDouble(3));
                }
            }

            // One row per configured hub even when that hub has no price: an omitted hub
            // is indistinguishable from a hub that does not exist, and the user cannot tell
            // "this item is not sold there" from "the panel forgot to look".
            foreach (var hub in TradeHubs.All)
            {
                found.TryGetValue(hub.RegionId, out var price);
                rows.Add(new HubPriceRow(
                    hub.Name,
                    hub.RegionId,
                    price?.BuyPrice,
                    price?.SellPrice,
                    price is null ? null : Eve.Domain.Market.MarketDepth.SellPriceReliable(price)));
            }
        }
        catch (SqliteException)
        {
            // The caller renders an empty comparison; a database that is unreadable should
            // not take the query page down with it.
            return new HubPriceComparison(typeId, []);
        }

        return new HubPriceComparison(typeId, rows);
    }
}