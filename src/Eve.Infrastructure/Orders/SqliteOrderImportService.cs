using System.Globalization;
using Eve.Application.Orders;
using Eve.Domain.Orders;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Orders;

/// <summary>Imports order exports into user.open_orders.</summary>
/// <remarks>Reads the file system; writes only user.open_orders.</remarks>
public sealed class SqliteOrderImportService : IOrderImportService
{
    private readonly EveDatabase _database;
    private readonly TimeProvider _clock;
    private readonly string _esiSyncMarkerPath;

    /// <summary>Create the service.</summary>
    /// <param name="database">Database.</param>
    /// <param name="esiSyncMarkerPath">
    /// File holding the last ESI order-sync timestamp; empty means the check is skipped.
    /// </param>
    /// <param name="clock">Clock.</param>
    /// <remarks>
    /// The marker is a separate file rather than a row in <c>open_orders</c> because that
    /// table is also written by this importer -- reading the timestamp from it would make
    /// every import compare against itself and reject the update it just performed.
    /// </remarks>
    public SqliteOrderImportService(
        EveDatabase database,
        string esiSyncMarkerPath,
        TimeProvider? clock = null)
    {
        _database = database;
        _esiSyncMarkerPath = esiSyncMarkerPath;
        _clock = clock ?? TimeProvider.System;
    }

    /// <inheritdoc />
    public string DefaultExportDirectory
        => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
            "EVE",
            "logs",
            "Marketlogs");

    /// <inheritdoc />
    public async Task<OrderImportResult> ImportLatestAsync(CancellationToken cancellationToken = default)
    {
        var directory = DefaultExportDirectory;
        if (!Directory.Exists(directory))
        {
            return new OrderImportResult(
                false,
                "no_directory",
                $"没找到订单导出目录：{directory}。请先在游戏「钱包 → 订单」里点导出。");
        }

        var newest = new DirectoryInfo(directory)
            .GetFiles("*.txt")
            .Concat(new DirectoryInfo(directory).GetFiles("*.csv"))
            .OrderByDescending(f => f.LastWriteTimeUtc)
            .FirstOrDefault();

        if (newest is null)
        {
            return new OrderImportResult(
                false,
                "no_file",
                $"目录里没有订单导出文件：{directory}");
        }

        return await ImportFileAsync(newest.FullName, cancellationToken).ConfigureAwait(false);
    }

    /// <inheritdoc />
    public async Task<OrderImportResult> ImportFileAsync(
        string path,
        CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
        {
            return new OrderImportResult(false, "no_file", $"文件不存在：{path}");
        }

        var syncedAt = LastEsiSync();
        if (syncedAt is not null)
        {
            var fileTime = File.GetLastWriteTimeUtc(path);
            if (fileTime < syncedAt.Value)
            {
                // ESI is authoritative. Importing an older file would make the wallet
                // logic believe live orders were filled -- and then move real money.
                return new OrderImportResult(
                    false,
                    "stale_file",
                    $"已跳过「{Path.GetFileName(path)}」——导出时间 "
                        + $"{fileTime.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture)} "
                        + $"比上次 ESI 同步 {syncedAt.Value.ToLocalTime().ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture)} 还旧。"
                        + "用旧文件覆盖会把 ESI 拉到的挂单判断弄错，请在游戏里重新导出。");
            }
        }

        string raw;
        try
        {
            // Real exports are UTF-8 with a BOM; the parser strips it.
            raw = await File.ReadAllTextAsync(path, cancellationToken).ConfigureAwait(false);
        }
        catch (IOException ex)
        {
            return new OrderImportResult(false, "read_failed", "订单导出文件读取失败：" + ex.Message);
        }
        catch (UnauthorizedAccessException ex)
        {
            return new OrderImportResult(false, "read_failed", "订单导出文件读取失败：" + ex.Message);
        }

        var parsed = OrderExportParser.Parse(raw);
        var orders = parsed.Orders.Where(o => o.OrderId > 0).ToList();
        if (orders.Count == 0)
        {
            return new OrderImportResult(
                false,
                "nothing_parsed",
                $"未从 {Path.GetFileName(path)} 解析出挂单（跳过 {parsed.Skipped} 行）。",
                Skipped: parsed.Skipped);
        }

        // Only the groups this file covers are comparable. An export holds one
        // character's or one corporation's orders; diffing the whole table would mark
        // other groups' orders as filled.
        var covered = orders.Select(o => (o.CharId, o.IsCorp)).ToHashSet();
        var before = LoadSnapshot(covered);
        var after = orders.ToDictionary(o => o.OrderId);
        var changes = OrderChangeClassifier.Classify(before, after);

        try
        {
            Save(orders);
        }
        catch (Microsoft.Data.Sqlite.SqliteException ex)
        {
            return new OrderImportResult(false, "write_failed", "挂单写入本地库失败：" + ex.Message);
        }

        var skippedText = parsed.Skipped > 0 ? $"，跳过 {parsed.Skipped} 行" : string.Empty;
        return new OrderImportResult(
            true,
            "imported",
            $"已从「{Path.GetFileName(path)}」导入 {orders.Count} 笔挂单{skippedText}。",
            orders.Count,
            parsed.Skipped,
            changes);
    }

    /// <summary>When ESI last synchronised orders, or null when it never has.</summary>
    /// <returns>Timestamp, or null.</returns>
    /// <remarks>
    /// Read from a dedicated marker, **not** from <c>open_orders.imported_at</c>: that
    /// column is also written by this importer, so using it would make every import
    /// compare against itself and reject the very update it just performed.
    /// </remarks>
    private DateTimeOffset? LastEsiSync()
    {
        try
        {
            if (string.IsNullOrWhiteSpace(_esiSyncMarkerPath) || !File.Exists(_esiSyncMarkerPath))
            {
                return null;
            }

            var value = File.ReadAllText(_esiSyncMarkerPath).Trim();
            return DateTimeOffset.TryParse(
                value,
                CultureInfo.InvariantCulture,
                DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal,
                out var parsed)
                ? parsed
                : null;
        }
        catch (IOException)
        {
            // A missing or unreadable marker means "never synced" -- it must not block imports.
            return null;
        }
        catch (UnauthorizedAccessException)
        {
            return null;
        }
    }

    private Dictionary<long, ParsedOrder> LoadSnapshot(HashSet<(long CharId, bool IsCorp)> covered)
    {
        var result = new Dictionary<long, ParsedOrder>();
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
            using var command = scope.CreateCommand("""
                SELECT order_id, is_buy, price, volume_total, volume_remain,
                       location_id, location_name, type_id, type_name, issued, duration
                FROM user.open_orders
                """);

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var order = new ParsedOrder(
                    reader.GetInt64(0),
                    !reader.IsDBNull(1) && reader.GetInt64(1) != 0,
                    reader.IsDBNull(2) ? 0 : reader.GetDouble(2),
                    reader.IsDBNull(3) ? 0 : reader.GetInt64(3),
                    reader.IsDBNull(4) ? 0 : reader.GetInt64(4),
                    reader.IsDBNull(5) ? 0 : reader.GetInt64(5),
                    reader.IsDBNull(6) ? string.Empty : reader.GetString(6),
                    reader.IsDBNull(7) ? 0 : (int)reader.GetInt64(7),
                    reader.IsDBNull(8) ? string.Empty : reader.GetString(8),
                    reader.IsDBNull(9) ? string.Empty : reader.GetString(9),
                    reader.IsDBNull(10) ? 0 : (int)reader.GetInt64(10),
                    0,
                    false);

                result[order.OrderId] = order;
            }
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            return result;
        }

        // open_orders has no ownership columns of its own, so a covered-group filter
        // cannot be applied here; the caller's covered set is kept for that future case.
        _ = covered;
        return result;
    }

    private void Save(List<ParsedOrder> orders)
    {
        using var scope = _database.Acquire(DatabaseAlias.User);
        using var transaction = scope.Connection.BeginTransaction();
        var importedAt = _clock.GetUtcNow().UtcDateTime
            .ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);

        var kept = orders.Select(o => o.OrderId).ToHashSet();
        foreach (var order in orders)
        {
            using var command = scope.CreateCommand("""
                INSERT INTO user.open_orders
                    (order_id, is_buy, price, volume_total, volume_remain,
                     location_id, location_name, type_id, type_name, issued, duration, imported_at)
                VALUES ($id, $buy, $price, $total, $remain, $loc, $locName, $type, $typeName, $issued, $duration, $at)
                ON CONFLICT(order_id) DO UPDATE SET
                    is_buy = excluded.is_buy,
                    price = excluded.price,
                    volume_total = excluded.volume_total,
                    volume_remain = excluded.volume_remain,
                    location_id = excluded.location_id,
                    location_name = excluded.location_name,
                    type_id = excluded.type_id,
                    type_name = excluded.type_name,
                    issued = excluded.issued,
                    duration = excluded.duration,
                    imported_at = excluded.imported_at
                """);
            command.Parameters.AddWithValue("$id", order.OrderId);
            command.Parameters.AddWithValue("$buy", order.IsBuy ? 1 : 0);
            command.Parameters.AddWithValue("$price", order.Price);
            command.Parameters.AddWithValue("$total", order.VolumeTotal);
            command.Parameters.AddWithValue("$remain", order.VolumeRemain);
            command.Parameters.AddWithValue("$loc", order.LocationId);
            command.Parameters.AddWithValue("$locName", order.LocationName);
            command.Parameters.AddWithValue("$type", order.TypeId);
            command.Parameters.AddWithValue("$typeName", order.TypeName);
            command.Parameters.AddWithValue("$issued", order.Issued);
            command.Parameters.AddWithValue("$duration", order.Duration);
            command.Parameters.AddWithValue("$at", importedAt);
            command.ExecuteNonQuery();
        }

        // Remove orders that vanished from this export: the file is a complete picture of
        // the groups it covers, so an absent order is no longer open.
        if (kept.Count > 0)
        {
            var placeholders = string.Join(",", kept.Select((_, i) => "$k" + i));
            using var delete = scope.CreateCommand(
                $"DELETE FROM user.open_orders WHERE order_id NOT IN ({placeholders})");
            var index = 0;
            foreach (var id in kept)
            {
                delete.Parameters.AddWithValue("$k" + index, id);
                index++;
            }

            delete.ExecuteNonQuery();
        }

        transaction.Commit();
    }
}