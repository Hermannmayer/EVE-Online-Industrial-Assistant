using System.Globalization;
using Eve.Application.Market;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Market;

/// <summary>Writes contract item lists into mkt.contract_items.</summary>
/// <remarks>
/// <para>
/// The column list mirrors v1's <c>save_items_batch</c>. Two details there are easy to get
/// wrong: the pair (contract_id, record_id) is the primary key, so a re-run must replace
/// rather than append; and ESI's run count is spelled <c>runs</c>, not <c>run</c> --
/// reading the wrong key silently pins every blueprint copy at 1 run.
/// </para>
/// <para>
/// Each contract is written in its own transaction together with its marker. A single big
/// transaction would mean one malformed row discards a whole pass of network work.
/// </para>
/// </remarks>
public sealed class SqliteContractItemsFiller : IContractItemsFiller
{
    // 表名不带 schema 前缀，与 EsiContractRefreshService 一致：
    // 每个作用域只挂载一个库，不带前缀的名字就解析到它。写成 market.xxx 会报
    // 「no such table」——别名是 mkt，不是 market。
    private const string ItemDeleteSql =
        "DELETE FROM contract_items WHERE contract_id = $contract";

    private const string ItemInsertSql =
        "INSERT OR REPLACE INTO contract_items " +
        "(contract_id, record_id, item_id, type_id, quantity, is_blueprint_copy, " +
        " is_included, material_efficiency, time_efficiency, runs) " +
        "VALUES ($contract, $record, $item, $type, $quantity, $isCopy, " +
        " $isIncluded, $me, $te, $runs)";

    private const string MarkFetchedSql =
        "UPDATE public_contracts SET items_fetched_at = $stamp WHERE contract_id = $contract";

    private readonly EveDatabase _database;
    private readonly IContractItemSource _source;
    private readonly TimeProvider _clock;

    /// <summary>Create the filler.</summary>
    /// <param name="database">Database hub.</param>
    /// <param name="source">Item source.</param>
    /// <param name="clock">Clock for the fetched marker.</param>
    public SqliteContractItemsFiller(
        EveDatabase database,
        IContractItemSource source,
        TimeProvider? clock = null)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(source);
        _database = database;
        _source = source;
        _clock = clock ?? TimeProvider.System;
    }

    /// <inheritdoc />
    public async Task<ContractItemsFillResult> FillMissingAsync(
        int? regionId = null,
        string? contractType = null,
        int maxContracts = 500,
        IProgress<string>? progress = null,
        CancellationToken ct = default)
    {
        var pending = LoadPending(regionId, contractType, Math.Max(1, maxContracts));
        if (pending.Count == 0)
        {
            return new ContractItemsFillResult(0, 0, 0, 0, 0);
        }

        progress?.Report($"待补齐明细的合同 {pending.Count} 条");

        var filled = 0;
        var gone = 0;
        var failed = 0;
        var written = 0;

        foreach (var contractId in pending)
        {
            ct.ThrowIfCancellationRequested();

            ContractItemsFetch fetch;
            try
            {
                fetch = await _source.FetchAsync(contractId, ct).ConfigureAwait(false);
            }
            catch (HttpRequestException)
            {
                // 网络抖动：不标记，下一轮重试。标记了会让这条合同永远没有明细。
                failed++;
                continue;
            }
            catch (TaskCanceledException) when (!ct.IsCancellationRequested)
            {
                failed++;
                continue;
            }

            if (!fetch.Found)
            {
                // 404/403：合同已过期或被接单。重试不可能成功，
                // 留着只会让这几条死合同一直占着队列。
                MarkFetched(contractId);
                gone++;
                continue;
            }

            written += Write(contractId, fetch.Items);
            filled++;

            if (filled % 50 == 0)
            {
                progress?.Report($"已补齐 {filled} 条合同，写入 {written} 行物品");
            }
        }

        return new ContractItemsFillResult(pending.Count, filled, gone, failed, written);
    }

    private List<long> LoadPending(int? regionId, string? contractType, int limit)
    {
        // 铁律：type = 'courier' 永远不调用 ESI /contracts/public/items/。
        if (string.Equals(contractType, "courier", StringComparison.OrdinalIgnoreCase))
        {
            return [];
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);

        var sql = "SELECT contract_id FROM public_contracts WHERE items_fetched_at IS NULL AND LOWER(COALESCE(type, '')) != 'courier'";
        if (regionId is > 0)
        {
            sql += " AND region_id = $region";
        }

        if (!string.IsNullOrWhiteSpace(contractType))
        {
            sql += " AND type = $type";
        }

        sql += " ORDER BY date_expired DESC LIMIT $limit";

        using var command = scope.CreateCommand(sql);
        if (regionId is > 0)
        {
            command.Parameters.AddWithValue("$region", regionId.Value);
        }

        if (!string.IsNullOrWhiteSpace(contractType))
        {
            command.Parameters.AddWithValue("$type", contractType);
        }

        command.Parameters.AddWithValue("$limit", limit);

        var result = new List<long>(limit);
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            result.Add(reader.GetInt64(0));
        }

        return result;
    }

    private int Write(long contractId, IReadOnlyList<ContractItemRow> items)
    {
        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var transaction = scope.Connection.BeginTransaction();

        // 先删后插：同一合同的 record_id 可能改变（ESI 重发），
        // 只 INSERT OR REPLACE 会把旧的多余行留在表里。
        using (var delete = scope.CreateCommand(ItemDeleteSql))
        {
            delete.Transaction = transaction;
            delete.Parameters.AddWithValue("$contract", contractId);
            delete.ExecuteNonQuery();
        }

        foreach (var item in items)
        {
            using var insert = scope.CreateCommand(ItemInsertSql);
            insert.Transaction = transaction;
            insert.Parameters.AddWithValue("$contract", contractId);
            insert.Parameters.AddWithValue("$record", item.RecordId);
            insert.Parameters.AddWithValue("$item", item.ItemId is { } id ? id : DBNull.Value);
            insert.Parameters.AddWithValue("$type", item.TypeId);
            insert.Parameters.AddWithValue("$quantity", item.Quantity);
            insert.Parameters.AddWithValue("$isCopy", item.IsBlueprintCopy ? 1 : 0);
            insert.Parameters.AddWithValue("$isIncluded", item.IsIncluded ? 1 : 0);
            insert.Parameters.AddWithValue("$me", item.MaterialEfficiency);
            insert.Parameters.AddWithValue("$te", item.TimeEfficiency);
            insert.Parameters.AddWithValue("$runs", item.Runs);
            insert.ExecuteNonQuery();
        }

        using (var mark = scope.CreateCommand(MarkFetchedSql))
        {
            mark.Transaction = transaction;
            mark.Parameters.AddWithValue("$stamp", Stamp());
            mark.Parameters.AddWithValue("$contract", contractId);
            mark.ExecuteNonQuery();
        }

        transaction.Commit();
        return items.Count;
    }

    private void MarkFetched(long contractId)
    {
        using var scope = _database.Acquire(DatabaseAlias.Market);
        using var command = scope.CreateCommand(MarkFetchedSql);
        command.Parameters.AddWithValue("$stamp", Stamp());
        command.Parameters.AddWithValue("$contract", contractId);
        command.ExecuteNonQuery();
    }

    private string Stamp() =>
        _clock.GetUtcNow().UtcDateTime.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
}
