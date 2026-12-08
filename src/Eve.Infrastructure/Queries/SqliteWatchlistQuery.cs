using Eve.Application.Queries;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>关注列表查询（SQLite 实现）。</summary>
/// <remarks>只读 user 库与 mkt 库；user 是关注数据源，mkt 只用于取加入时的锚点价。</remarks>
public sealed class SqliteWatchlistQuery : IWatchlistQuery
{
    private const string Sql = """
        SELECT w.id, w.type_id, i.zh_name, w.region_id, w.note,
               w.price_threshold_buy, w.price_threshold_sell,
               w.last_buy_price, w.last_sell_price, w.added_price, w.created_at
        FROM user.watchlist_items w
        LEFT JOIN ref.item i ON i.type_id = w.type_id
        ORDER BY w.created_at DESC, w.id DESC
        """;

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">数据库。</param>
    public SqliteWatchlistQuery(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public IReadOnlyList<WatchlistRow> ListAll()
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User, DatabaseAlias.Ref);
        using var command = scope.CreateCommand(Sql);
        using var reader = command.ExecuteReader();

        var rows = new List<WatchlistRow>();
        while (reader.Read())
        {
            rows.Add(new WatchlistRow(
                Id: reader.GetInt64(0),
                TypeId: reader.GetInt32(1),
                ItemName: reader.IsDBNull(2) ? null : reader.GetString(2),
                RegionId: reader.GetInt32(3),
                Note: reader.IsDBNull(4) ? null : reader.GetString(4),
                ThresholdBuy: reader.IsDBNull(5) ? null : reader.GetDouble(5),
                ThresholdSell: reader.IsDBNull(6) ? null : reader.GetDouble(6),
                LastBuyPrice: reader.IsDBNull(7) ? null : reader.GetDouble(7),
                LastSellPrice: reader.IsDBNull(8) ? null : reader.GetDouble(8),
                AddedPrice: reader.IsDBNull(9) ? null : reader.GetDouble(9),
                CreatedAt: reader.IsDBNull(10) ? null : reader.GetString(10)));
        }

        return rows;
    }
}

/// <summary>关注列表写入（SQLite 实现）。</summary>
/// <remarks>只写 user 库。mkt 库只读取锚点价，不写。</remarks>
public sealed class SqliteWatchlistRepository : IWatchlistRepository
{
    /// <summary>「加入时价格」的取价区域：恒定 Jita。</summary>
    /// <remarks>
    /// v1 的口径：关注表要的是「加入时的市价」锚点，**与关注的 region_id 无关**。
    /// 用关注区域取价会让同一个物品因关注的市场不同而锚点不同，
    /// 那样「涨跌%」就没有可比性了。
    /// </remarks>
    private const int AddedPriceRegionId = 10000002;

    private readonly EveDatabase _database;

    /// <summary>创建仓库。</summary>
    /// <param name="database">数据库。</param>
    public SqliteWatchlistRepository(EveDatabase database) => _database = database;

    /// <inheritdoc />
    public long? Add(int typeId, int regionId, string? note)
    {
        if (typeId <= 0)
        {
            return null;
        }

        using var scope = _database.Acquire(DatabaseAlias.User, DatabaseAlias.Market);
        using var transaction = scope.Connection.BeginTransaction();

        var addedPrice = ReadAddedPrice(scope, typeId);

        using (var insert = scope.CreateCommand("""
            INSERT INTO user.watchlist_items
                (type_id, region_id, note, added_price, created_at, updated_at)
            VALUES ($type, $region, $note, $added, datetime('now'), datetime('now'))
            """))
        {
            insert.Transaction = transaction;
            insert.Parameters.AddWithValue("$type", typeId);
            insert.Parameters.AddWithValue("$region", regionId);
            insert.Parameters.AddWithValue("$note", (object?)note ?? DBNull.Value);
            insert.Parameters.AddWithValue("$added", (object?)addedPrice ?? DBNull.Value);
            insert.ExecuteNonQuery();
        }

        using var idCommand = scope.CreateCommand("SELECT last_insert_rowid()");
        idCommand.Transaction = transaction;
        var id = Convert.ToInt64(idCommand.ExecuteScalar(), System.Globalization.CultureInfo.InvariantCulture);

        transaction.Commit();
        return id;
    }

    /// <summary>读加入时的 Jita 卖价。</summary>
    /// <param name="scope">连接作用域。</param>
    /// <param name="typeId">物品类型 ID。</param>
    /// <returns>卖价；没有记录或价格为空时为 null。</returns>
    /// <remarks>
    /// **取不到返回 null，不拿 0 冒充**：0 在本程序里意味着「没数据」，
    /// 用 0 当锚点会让「涨跌%」算成无穷大或 −100%。
    /// 纯读取，无副作用。
    /// </remarks>
    private static double? ReadAddedPrice(EveConnectionScope scope, int typeId)
    {
        using var command = scope.CreateCommand("""
            SELECT sell_price FROM mkt.market_prices
            WHERE type_id = $type AND region_id = $region AND sell_price > 0
            ORDER BY fetch_time DESC LIMIT 1
            """);
        command.Parameters.AddWithValue("$type", typeId);
        command.Parameters.AddWithValue("$region", AddedPriceRegionId);

        var value = command.ExecuteScalar();
        return value is null or DBNull ? null : Convert.ToDouble(value, System.Globalization.CultureInfo.InvariantCulture);
    }

    /// <inheritdoc />
    public bool Remove(long id)
    {
        if (id <= 0)
        {
            return false;
        }

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand("DELETE FROM user.watchlist_items WHERE id = $id");
        command.Parameters.AddWithValue("$id", id);
        return command.ExecuteNonQuery() > 0;
    }

    /// <inheritdoc />
    public bool SetThresholds(long id, double? buy, double? sell)
    {
        if (id <= 0)
        {
            return false;
        }

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand("""
            UPDATE user.watchlist_items
            SET price_threshold_buy = $buy,
                price_threshold_sell = $sell,
                updated_at = datetime('now')
            WHERE id = $id
            """);
        command.Parameters.AddWithValue("$id", id);
        command.Parameters.AddWithValue("$buy", (object?)buy ?? DBNull.Value);
        command.Parameters.AddWithValue("$sell", (object?)sell ?? DBNull.Value);
        return command.ExecuteNonQuery() > 0;
    }
}

