using System.Globalization;
using Eve.Application.Commands;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>库存写路径的 SQLite 实现。</summary>
/// <remarks>
/// <para>
/// 只写 <c>user.inventory_items</c>，每次调用一个显式事务。
/// </para>
/// <para>
/// **加物品按加权平均合并成本**（照 v1）：用户两次以不同价格买同一物品，
/// 直接覆盖成最新价会让「持仓成本」变成「最后一次买入价」，
/// 而那个数字既不是平均成本也不是任何一次的真实值。
/// </para>
/// </remarks>
public sealed class SqliteInventoryCommand : IInventoryCommand
{
    private readonly EveDatabase _database;

    /// <summary>创建命令对象。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteInventoryCommand(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public InventoryWriteResult AddItem(long hangarId, int typeId, long quantity, double costPrice = 0)
    {
        if (typeId <= 0)
        {
            return InventoryWriteResult.Fail("物品类型 id 无效。");
        }

        if (quantity <= 0)
        {
            return InventoryWriteResult.Fail("数量必须大于 0。");
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            // 先看是否已有同机库同物品的行。
            long existingId = 0;
            long oldQuantity = 0;
            double oldCost = 0;

            using (var probe = scope.CreateCommand(SelectSql))
            {
                probe.Transaction = transaction;
                probe.Parameters.AddWithValue("$hangar", hangarId);
                probe.Parameters.AddWithValue("$type", typeId);

                using var reader = probe.ExecuteReader();
                if (reader.Read())
                {
                    existingId = reader.GetInt64(0);
                    oldQuantity = reader.GetInt64(1);
                    oldCost = reader.IsDBNull(2) ? 0 : reader.GetDouble(2);
                }
            }

            var now = DateTime.UtcNow.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);

            if (existingId > 0)
            {
                var total = oldQuantity + quantity;
                // **加权平均**：(旧数量×旧成本 + 新数量×新成本) ÷ 总数量。
                var average = total > 0 ? ((oldQuantity * oldCost) + (quantity * costPrice)) / total : 0;

                using var update = scope.CreateCommand(UpdateSql);
                update.Transaction = transaction;
                update.Parameters.AddWithValue("$qty", total);
                update.Parameters.AddWithValue("$cost", Math.Round(average, 2));
                update.Parameters.AddWithValue("$at", now);
                update.Parameters.AddWithValue("$id", existingId);
                update.ExecuteNonQuery();

                transaction.Commit();
                return InventoryWriteResult.Success(existingId);
            }

            using (var insert = scope.CreateCommand(InsertSql))
            {
                insert.Transaction = transaction;
                insert.Parameters.AddWithValue("$hangar", hangarId);
                insert.Parameters.AddWithValue("$type", typeId);
                insert.Parameters.AddWithValue("$qty", quantity);
                insert.Parameters.AddWithValue("$cost", Math.Round(costPrice, 2));
                insert.Parameters.AddWithValue("$at", now);
                insert.ExecuteNonQuery();
            }

            long newId;
            using (var lastId = scope.CreateCommand("SELECT last_insert_rowid()"))
            {
                lastId.Transaction = transaction;
                newId = Convert.ToInt64(lastId.ExecuteScalar(), CultureInfo.InvariantCulture);
            }

            transaction.Commit();
            return InventoryWriteResult.Success(newId);
        }
        catch (SqliteException ex)
        {
            return InventoryWriteResult.Fail("写入失败（数据库错误）：" + ex.Message);
        }
    }

    /// <inheritdoc />
    public InventoryWriteResult SetQuantity(
        long hangarId,
        int typeId,
        long quantity,
        double? costPrice = null)
    {
        if (typeId <= 0)
        {
            return InventoryWriteResult.Fail("物品类型 id 无效。");
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            long existingId = 0;
            using (var probe = scope.CreateCommand(
                "SELECT id FROM user.inventory_items WHERE hangar_id = $hangar AND type_id = $type"))
            {
                probe.Transaction = transaction;
                probe.Parameters.AddWithValue("$hangar", hangarId);
                probe.Parameters.AddWithValue("$type", typeId);
                var value = probe.ExecuteScalar();
                if (value is not null)
                {
                    existingId = Convert.ToInt64(value, CultureInfo.InvariantCulture);
                }
            }

            // 数量 ≤ 0 等于「这件东西没有了」—— 删行，而不是留一条 0 数量的记录。
            // 留 0 会让「库存 0」与「没录入过」在界面上看起来一样，但语义不同。
            if (quantity <= 0)
            {
                if (existingId > 0)
                {
                    using var delete = scope.CreateCommand(DeleteByIdSql);
                    delete.Transaction = transaction;
                    delete.Parameters.AddWithValue("$id", existingId);
                    delete.ExecuteNonQuery();
                }

                transaction.Commit();
                return InventoryWriteResult.Success(existingId);
            }

            var now = DateTime.UtcNow.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);

            if (existingId > 0)
            {
                // costPrice 为 null 时**保留现值**：用户只改数量不该顺手把成本抹成 0。
                using var update = scope.CreateCommand(
                    costPrice is null ? UpdateQuantitySql : UpdateQuantityAndCostSql);
                update.Transaction = transaction;
                update.Parameters.AddWithValue("$qty", quantity);
                if (costPrice is not null)
                {
                    update.Parameters.AddWithValue("$cost", Math.Round(costPrice.Value, 2));
                }

                update.Parameters.AddWithValue("$at", now);
                update.Parameters.AddWithValue("$id", existingId);
                update.ExecuteNonQuery();

                transaction.Commit();
                return InventoryWriteResult.Success(existingId);
            }

            using (var insert = scope.CreateCommand(InsertSql))
            {
                insert.Transaction = transaction;
                insert.Parameters.AddWithValue("$hangar", hangarId);
                insert.Parameters.AddWithValue("$type", typeId);
                insert.Parameters.AddWithValue("$qty", quantity);
                insert.Parameters.AddWithValue("$cost", Math.Round(costPrice ?? 0, 2));
                insert.Parameters.AddWithValue("$at", now);
                insert.ExecuteNonQuery();
            }

            long newId;
            using (var lastId = scope.CreateCommand("SELECT last_insert_rowid()"))
            {
                lastId.Transaction = transaction;
                newId = Convert.ToInt64(lastId.ExecuteScalar(), CultureInfo.InvariantCulture);
            }

            transaction.Commit();
            return InventoryWriteResult.Success(newId);
        }
        catch (SqliteException ex)
        {
            return InventoryWriteResult.Fail("写入失败（数据库错误）：" + ex.Message);
        }
    }

    /// <inheritdoc />
    public InventoryWriteResult RemoveItem(long itemId)
    {
        if (itemId <= 0)
        {
            return InventoryWriteResult.Fail("库存行 id 无效。");
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            using var command = scope.CreateCommand(DeleteByIdSql);
            command.Transaction = transaction;
            command.Parameters.AddWithValue("$id", itemId);
            var affected = command.ExecuteNonQuery();

            transaction.Commit();

            return affected > 0
                ? InventoryWriteResult.Success(itemId)
                : InventoryWriteResult.Fail("没有找到该库存行。");
        }
        catch (SqliteException ex)
        {
            return InventoryWriteResult.Fail("删除失败（数据库错误）：" + ex.Message);
        }
    }

    private const string SelectSql =
        "SELECT id, quantity, cost_price FROM user.inventory_items " +
        "WHERE hangar_id = $hangar AND type_id = $type LIMIT 1";

    private const string InsertSql =
        "INSERT INTO user.inventory_items (hangar_id, type_id, quantity, cost_price, created_at) " +
        "VALUES ($hangar, $type, $qty, $cost, $at)";

    private const string UpdateSql =
        "UPDATE user.inventory_items SET quantity = $qty, cost_price = $cost, created_at = $at " +
        "WHERE id = $id";

    private const string UpdateQuantitySql =
        "UPDATE user.inventory_items SET quantity = $qty, created_at = $at WHERE id = $id";

    private const string UpdateQuantityAndCostSql =
        "UPDATE user.inventory_items SET quantity = $qty, cost_price = $cost, created_at = $at " +
        "WHERE id = $id";

    private const string DeleteByIdSql = "DELETE FROM user.inventory_items WHERE id = $id";
}
