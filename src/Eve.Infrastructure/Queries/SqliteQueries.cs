using Eve.Application.Queries;
using Eve.Domain.Market;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Queries;

/// <summary>物品查询的 SQLite 实现。**只读**：一律走 <see cref="EveDatabase.AcquireReadOnly"/>。</summary>
public sealed class SqliteItemQuery : IItemQuery
{
    // 注意 c.zh_name：本机 database/reference.db 的 category 表 47 行**名称全为空串**
    // （v1 自己也只拿这张表做 SELECT COUNT(*) 的存在性检查，从未显示它的名字）。
    // 查询仍然 JOIN 它——表结构如此，将来的数据可能填上名字；但 UI 不该依赖它，
    // 分组名用 item 自带的 zh_group_name（实测有值）。
    private const string SelectColumns =
        "i.type_id, i.zh_name, i.en_name, i.group_id, i.zh_group_name, i.category_id, c.zh_name, i.volume";

    private const string FromJoin =
        "FROM ref.item i LEFT JOIN ref.category c ON c.category_id = i.category_id";

    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteItemQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<ItemSummary> SearchByName(string? keyword, int limit)
    {
        if (limit <= 0)
        {
            return [];
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
        using var command = scope.CreateCommand(
            $"SELECT {SelectColumns} {FromJoin} " +
            "WHERE ($keyword IS NULL OR i.zh_name LIKE $pattern OR i.en_name LIKE $pattern) " +
            "ORDER BY i.type_id LIMIT $limit");

        var trimmed = string.IsNullOrWhiteSpace(keyword) ? null : keyword.Trim();
        command.Parameters.AddWithValue("$keyword", trimmed is null ? DBNull.Value : trimmed);
        command.Parameters.AddWithValue("$pattern", trimmed is null ? DBNull.Value : "%" + trimmed + "%");
        command.Parameters.AddWithValue("$limit", limit);

        using var reader = command.ExecuteReader();
        var results = new List<ItemSummary>();
        while (reader.Read())
        {
            results.Add(Read(reader));
        }

        return results;
    }

    /// <inheritdoc />
    public ItemSummary? Find(int typeId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
        using var command = scope.CreateCommand($"SELECT {SelectColumns} {FromJoin} WHERE i.type_id = $id");
        command.Parameters.AddWithValue("$id", typeId);

        using var reader = command.ExecuteReader();
        return reader.Read() ? Read(reader) : null;
    }

    private static ItemSummary Read(SqliteDataReader reader) => new(
        reader.GetInt32(0),
        reader.IsDBNull(1) ? null : reader.GetString(1),
        reader.IsDBNull(2) ? null : reader.GetString(2),
        reader.IsDBNull(3) ? null : reader.GetInt32(3),
        reader.IsDBNull(4) ? null : reader.GetString(4),
        reader.IsDBNull(5) ? null : reader.GetInt32(5),
        reader.IsDBNull(6) ? null : reader.GetString(6),
        reader.IsDBNull(7) ? null : reader.GetDouble(7));
}

/// <summary>市场行情查询的 SQLite 实现。**只读**。</summary>
public sealed class SqliteMarketPriceQuery : IMarketPriceQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteMarketPriceQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public IReadOnlyList<MarketPriceRow> GetMany(IReadOnlyCollection<int> typeIds, int regionId)
    {
        ArgumentNullException.ThrowIfNull(typeIds);
        if (typeIds.Count == 0)
        {
            return [];
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);

        // 参数化 IN 列表：动态拼占位符，值仍走参数绑定（不拼字符串）。
        var placeholders = string.Join(", ", typeIds.Select((_, index) => "$p" + index));
        using var command = scope.CreateCommand(
            "SELECT type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time " +
            "FROM mkt.market_prices WHERE region_id = $region AND type_id IN (" + placeholders + ")");

        command.Parameters.AddWithValue("$region", regionId);
        var index = 0;
        foreach (var typeId in typeIds)
        {
            command.Parameters.AddWithValue("$p" + index++, typeId);
        }

        using var reader = command.ExecuteReader();
        var results = new List<MarketPriceRow>(typeIds.Count);
        while (reader.Read())
        {
            results.Add(Read(reader));
        }

        return results;
    }

    /// <inheritdoc />
    public MarketPriceRow? Find(int typeId, int regionId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
        using var command = scope.CreateCommand(
            "SELECT type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume, fetch_time " +
            "FROM mkt.market_prices WHERE type_id = $id AND region_id = $region");
        command.Parameters.AddWithValue("$id", typeId);
        command.Parameters.AddWithValue("$region", regionId);

        using var reader = command.ExecuteReader();
        return reader.Read() ? Read(reader) : null;
    }

    private static MarketPriceRow Read(SqliteDataReader reader)
    {
        var snapshot = new MarketSnapshot(
            SellPrice: reader.IsDBNull(3) ? null : reader.GetDouble(3),
            BuyPrice: reader.IsDBNull(2) ? null : reader.GetDouble(2),
            SellVolume: reader.IsDBNull(6) ? null : reader.GetDouble(6),
            BuyVolume: reader.IsDBNull(5) ? null : reader.GetDouble(5));

        return new MarketPriceRow(
            reader.GetInt32(0),
            reader.GetInt32(1),
            reader.IsDBNull(2) ? null : reader.GetDouble(2),
            reader.IsDBNull(3) ? null : reader.GetDouble(3),
            // v1 的口径是「只有 > 0 才算有 adjusted_price」（仓库层 WHERE adjusted_price > 0）。
            // 0 必须折算成 null，否则 scoring 不会回退市价 EIV，安装费会被算成 0。
            reader.IsDBNull(4) || reader.GetDouble(4) <= 0 ? null : reader.GetDouble(4),
            reader.IsDBNull(5) ? 0L : reader.GetInt64(5),
            reader.IsDBNull(6) ? 0L : reader.GetInt64(6),
            MarketDepth.SellPriceReliable(snapshot),
            reader.IsDBNull(7) ? default : DateTimeOffset.Parse(reader.GetString(7), System.Globalization.CultureInfo.InvariantCulture));
    }
}

/// <summary>蓝图配方查询的 SQLite 实现。**只读**。</summary>
public sealed class SqliteBlueprintQuery : IBlueprintQuery
{
    private readonly EveDatabase _database;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteBlueprintQuery(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public BlueprintRecipeRow? FindByProduct(int productTypeId, string activity = "manufacturing")
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(activity);

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);

        BlueprintProductRow? product = null;
        using (var productCommand = scope.CreateCommand(
            "SELECT blueprint_type_id, activity, product_type_id, quantity, probability " +
            "FROM bp.blueprint_products WHERE product_type_id = $product AND activity = $activity " +
            "ORDER BY blueprint_type_id LIMIT 1"))
        {
            productCommand.Parameters.AddWithValue("$product", productTypeId);
            productCommand.Parameters.AddWithValue("$activity", activity);
            using var reader = productCommand.ExecuteReader();
            if (reader.Read())
            {
                product = new BlueprintProductRow(
                    reader.GetInt32(0),
                    reader.GetString(1),
                    reader.GetInt32(2),
                    reader.GetInt32(3),
                    reader.IsDBNull(4) ? null : reader.GetDouble(4));
            }
        }

        if (product is null)
        {
            return null;
        }

        BlueprintActivityRow? activityRow = null;
        using (var activityCommand = scope.CreateCommand(
            "SELECT blueprint_type_id, activity, time, max_production_limit " +
            "FROM bp.blueprint_activities WHERE blueprint_type_id = $bp AND activity = $activity LIMIT 1"))
        {
            activityCommand.Parameters.AddWithValue("$bp", product.BlueprintTypeId);
            activityCommand.Parameters.AddWithValue("$activity", activity);
            using var reader = activityCommand.ExecuteReader();
            if (reader.Read())
            {
                activityRow = new BlueprintActivityRow(
                    reader.GetInt32(0),
                    reader.GetString(1),
                    reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
                    reader.IsDBNull(3) ? null : reader.GetInt32(3));
            }
        }

        var materials = new List<BlueprintMaterialRow>();
        using (var materialCommand = scope.CreateCommand(
            "SELECT blueprint_type_id, activity, material_type_id, quantity, wastefactor " +
            "FROM bp.blueprint_materials WHERE blueprint_type_id = $bp AND activity = $activity " +
            "ORDER BY material_type_id"))
        {
            materialCommand.Parameters.AddWithValue("$bp", product.BlueprintTypeId);
            materialCommand.Parameters.AddWithValue("$activity", activity);
            using var reader = materialCommand.ExecuteReader();
            while (reader.Read())
            {
                materials.Add(new BlueprintMaterialRow(
                    reader.GetInt32(0),
                    reader.GetString(1),
                    reader.GetInt32(2),
                    reader.GetInt32(3),
                    reader.IsDBNull(4) ? 10 : reader.GetInt32(4)));
            }
        }

        return new BlueprintRecipeRow(product, activityRow, materials);
    }
}
