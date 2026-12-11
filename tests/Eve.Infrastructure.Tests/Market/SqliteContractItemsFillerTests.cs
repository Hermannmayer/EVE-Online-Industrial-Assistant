using Eve.Application.Market;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Market;
using Eve.Infrastructure.Schema;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Market;

public sealed class SqliteContractItemsFillerTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-cfill-" + Guid.NewGuid().ToString("N"));

    public SqliteContractItemsFillerTests() => Directory.CreateDirectory(_dir);

    public void Dispose()
    {
        SqliteConnection.ClearAllPools();
        try
        {
            Directory.Delete(_dir, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    private sealed class RecordingSource : IContractItemSource
    {
        public List<long> RequestedIds { get; } = [];

        public Task<ContractItemsFetch> FetchAsync(long contractId, CancellationToken cancellationToken = default)
        {
            RequestedIds.Add(contractId);
            return Task.FromResult(new ContractItemsFetch(
                Found: true,
                Items: [new ContractItemRow(1, 1001, 34, 100, true, false, 0, 0, 1)]));
        }
    }

    [Fact]
    public async Task Courier_contracts_are_never_fetched_from_esi()
    {
        var paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
        using var db = new EveDatabase(paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance)
            .EnsureInitializedAsync(TestContext.Current.CancellationToken);

        using (var scope = db.Acquire(DatabaseAlias.Market))
        {
            using var cmd = scope.CreateCommand(
                "INSERT INTO mkt.public_contracts (contract_id, region_id, type, items_fetched_at) VALUES " +
                "(101, 10000002, 'courier', NULL), " +
                "(102, 10000002, 'auction', NULL), " +
                "(103, 10000002, 'item_exchange', NULL)");
            cmd.ExecuteNonQuery();
        }

        var source = new RecordingSource();
        var filler = new SqliteContractItemsFiller(db, source);

        // Explicit courier filter returns empty immediately
        var courierOnly = await filler.FillMissingAsync(10000002, "courier", 10, ct: TestContext.Current.CancellationToken);
        Assert.Equal(0, courierOnly.Requested);
        Assert.Empty(source.RequestedIds);

        // Unfiltered fill must skip contract 101 (courier) and only fetch 102 and 103
        var all = await filler.FillMissingAsync(10000002, null, 10, ct: TestContext.Current.CancellationToken);
        Assert.Equal(2, all.Requested);
        Assert.Equal(2, all.Filled);
        Assert.DoesNotContain(101L, source.RequestedIds);
        Assert.Contains(102L, source.RequestedIds);
        Assert.Contains(103L, source.RequestedIds);
    }
}
