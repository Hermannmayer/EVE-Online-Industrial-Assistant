using Eve.Domain.Bom;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Bom;

/// <summary>用 SQLite 实现 <see cref="IBlueprintReader"/>，供 <see cref="BomExpander"/> 递归展开。</summary>
/// <remarks>
/// <para>
/// 读 blueprint 库（只读）。**两个方法都在每次调用时查库**，不做缓存：
/// BOM 展开本身是深度优先的一次性遍历，缓存只会引入「同一份数据在两次展开间变了」
/// 这类难查的不一致。
/// </para>
/// <para>
/// 同一产物挂多张蓝图时**取 run 数最多的那张**（通常是人造 BP 优于 BPO 之外的重复）：
/// 展开 BOM 的目的是「最少要做多少次」，取产出高的那张更接近用户的真实选择。
/// </para>
/// </remarks>
public sealed class SqliteBlueprintReader : IBlueprintReader
{
    private readonly EveDatabase _database;

    /// <summary>创建读取器。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteBlueprintReader(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public (int BlueprintTypeId, int PerRunOutput)? Product(
        int productTypeId,
        string activity = "manufacturing")
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var command = scope.CreateCommand(
            "SELECT blueprint_type_id, quantity FROM bp.blueprint_products " +
            "WHERE product_type_id = $product AND activity = $activity " +
            "ORDER BY quantity DESC LIMIT 1");
        command.Parameters.AddWithValue("$product", productTypeId);
        command.Parameters.AddWithValue("$activity", activity);

        using var result = command.ExecuteReader();
        return result.Read()
            ? (result.GetInt32(0), result.IsDBNull(1) ? 0 : result.GetInt32(1))
            : null;
    }

    /// <inheritdoc />
    public IReadOnlyList<(int MaterialTypeId, int Quantity, int Wastefactor)> Materials(
        int blueprintTypeId,
        string activity = "manufacturing")
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var command = scope.CreateCommand(
            // wastefactor 的 DDL 默认值是 10（EVE 的默认废料系数），不是 0 ——
            // 用 0 会让 ApplyMe 少算废料，成本系统性偏低。
            "SELECT material_type_id, quantity, COALESCE(wastefactor, 10) FROM bp.blueprint_materials " +
            "WHERE blueprint_type_id = $blueprint AND activity = $activity " +
            "ORDER BY material_type_id");
        command.Parameters.AddWithValue("$blueprint", blueprintTypeId);
        command.Parameters.AddWithValue("$activity", activity);

        var rows = new List<(int, int, int)>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            rows.Add((
                reader.GetInt32(0),
                reader.IsDBNull(1) ? 0 : reader.GetInt32(1),
                reader.IsDBNull(2) ? 10 : reader.GetInt32(2)));
        }

        return rows;
    }
}
