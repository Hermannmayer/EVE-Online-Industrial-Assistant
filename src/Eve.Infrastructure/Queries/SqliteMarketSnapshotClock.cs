using Eve.Application.Ai.Tools;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>从 <c>mkt.market_prices</c> 取快照时间。</summary>
/// <remarks>
/// <para>
/// 这个时间会写进每个工具结果的 <c>meta.as_of</c>，是模型「说价格必须带时间」的依据。
/// 没有它，模型会把几分钟前的快照说成现价。
/// </para>
/// <para>
/// 取不到时返回 null 而不是当前时间：**用当前时间冒充快照时间会让模型说错**。
/// null 时模型会说「不知道数据是什么时候的」，那才是诚实的。
/// </para>
/// </remarks>
public sealed class SqliteMarketSnapshotClock : IMarketSnapshotClock
{
    private const string Sql = "SELECT MAX(fetch_time) FROM mkt.market_prices";

    private readonly EveDatabase _database;

    /// <summary>创建时钟。</summary>
    /// <param name="database">连接工厂。</param>
    public SqliteMarketSnapshotClock(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public Task<string?> GetAsOfAsync(CancellationToken cancellationToken = default)
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Market);
            using var command = scope.CreateCommand(Sql);
            return Task.FromResult(command.ExecuteScalar() as string);
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            // 快照时间取不到不是致命错误：工具结果照样有数据，只是没有 as_of。
            return Task.FromResult<string?>(null);
        }
    }
}
