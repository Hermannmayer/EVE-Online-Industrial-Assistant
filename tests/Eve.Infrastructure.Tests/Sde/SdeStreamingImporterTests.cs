using Eve.Infrastructure.Data;
using Eve.Infrastructure.Schema;
using Eve.Infrastructure.Sde;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging.Abstractions;
using Xunit;

namespace Eve.Infrastructure.Tests.Sde;

public sealed class SdeStreamingImporterTests : IDisposable
{
    private readonly string _dir = Path.Combine(Path.GetTempPath(), "eve-sde-test-" + Guid.NewGuid().ToString("N"));
    private readonly string _sdeRoot;
    private readonly EveDatabasePaths _paths;

    public SdeStreamingImporterTests()
    {
        _sdeRoot = Path.Combine(_dir, "sde");
        Directory.CreateDirectory(Path.Combine(_sdeRoot, "fsd"));
        _paths = new EveDatabasePaths(
            Path.Combine(_dir, "reference.db"),
            Path.Combine(_dir, "market.db"),
            Path.Combine(_dir, "user.db"),
            Path.Combine(_dir, "blueprint.db"));
    }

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

    [Fact]
    public async Task SdeItemImporter_streams_yaml_and_preserves_existing_zh_name_when_missing()
    {
        using var db = new EveDatabase(_paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance)
            .EnsureInitializedAsync(TestContext.Current.CancellationToken);

        File.WriteAllText(Path.Combine(_sdeRoot, "fsd", "groups.yaml"), """
            18:
              name:
                en: Mineral
                zh: 矿物
            """);
        File.WriteAllText(Path.Combine(_sdeRoot, "fsd", "marketGroups.yaml"), """
            1857:
              nameID:
                en: Minerals
                zh: 矿物类
            """);
        File.WriteAllText(Path.Combine(_sdeRoot, "fsd", "types.yaml"), """
            10:
              name:
                en: Ignored Below StartTypeId
              groupID: 18
            34:
              groupID: 18
              marketGroupID: 1857
              volume: 0.01
              traits:
                types:
                  123:
                    - bonus: 5
              name:
                en: Tritanium
                zh: 三钛合金
            87136:
              groupID: 18
              volume: 1.0
              name:
                en: Incomplete Warden Projections
            """);

        // Pre-seed historical zh_name for 87136.
        using (var scope = db.Acquire(DatabaseAlias.Ref))
        using (var seed = scope.CreateCommand("INSERT INTO ref.item (type_id, en_name, zh_name) VALUES (87136, 'Old', '不完整的残缺典狱长投影')"))
        {
            seed.ExecuteNonQuery();
        }

        var count = new SdeItemImporter(db).Import(_sdeRoot, cancellationToken: TestContext.Current.CancellationToken);
        Assert.Equal(2, count);

        using var readScope = db.AcquireReadOnly(DatabaseAlias.Ref);
        using var cmd = readScope.CreateCommand("SELECT type_id, en_name, zh_name, en_group_name, zh_market_group_name, volume FROM item ORDER BY type_id");
        using var reader = cmd.ExecuteReader();

        Assert.True(reader.Read());
        Assert.Equal(34, reader.GetInt32(0));
        Assert.Equal("Tritanium", reader.GetString(1));
        Assert.Equal("三钛合金", reader.GetString(2));
        Assert.Equal("Mineral", reader.GetString(3));
        Assert.Equal("矿物类", reader.GetString(4));
        Assert.Equal(0.01, reader.GetDouble(5), 3);

        Assert.True(reader.Read());
        Assert.Equal(87136, reader.GetInt32(0));
        Assert.Equal("Incomplete Warden Projections", reader.GetString(1));
        Assert.Equal("不完整的残缺典狱长投影", reader.GetString(2));
        Assert.False(reader.Read());
    }

    [Fact]
    public async Task SdeBlueprintImporter_streams_yaml_and_writes_activities_materials_products()
    {
        using var db = new EveDatabase(_paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance)
            .EnsureInitializedAsync(TestContext.Current.CancellationToken);

        File.WriteAllText(Path.Combine(_sdeRoot, "fsd", "blueprints.yaml"), """
            687:
              activities:
                manufacturing:
                  materials:
                    - quantity: 100
                      typeID: 34
                  products:
                    - probability: 1.0
                      quantity: 1
                      typeID: 587
                  skills:
                    - level: 1
                      typeID: 3380
                  time: 600
              maxProductionLimit: 300
            """);

        var result = new SdeBlueprintImporter(db).Import(_sdeRoot, cancellationToken: TestContext.Current.CancellationToken);
        Assert.Equal(1, result.Products);
        Assert.Equal(1, result.Materials);
        Assert.Equal(1, result.Activities);

        using var readScope = db.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var cmd = readScope.CreateCommand("SELECT time, max_production_limit FROM blueprint_activities WHERE blueprint_type_id = 687 AND activity = 'manufacturing'");
        using var reader = cmd.ExecuteReader();
        Assert.True(reader.Read());
        Assert.Equal(600, reader.GetInt32(0));
        Assert.Equal(300, reader.GetInt32(1));
    }

    [Fact]
    public async Task SdeDogmaImporter_streams_typeDogma_into_item_dogma_and_structure_rigs()
    {
        using var db = new EveDatabase(_paths);
        await new SqliteSchemaInitializer(db, NullLogger<SqliteSchemaInitializer>.Instance)
            .EnsureInitializedAsync(TestContext.Current.CancellationToken);

        using (var scope = db.Acquire(DatabaseAlias.Ref))
        using (var seed = scope.CreateCommand("""
            INSERT INTO ref.item (type_id, en_name, group_id, en_group_name) VALUES
              (27170, 'Beancounter Industry BX-802', 744, 'Cyber Production'),
              (37160, 'Standup M-Set Material Efficiency I', 1819, 'Rig'),
              (99999, 'Ignored Item', 18, 'Mineral');
            """))
        {
            seed.ExecuteNonQuery();
        }

        File.WriteAllText(Path.Combine(_sdeRoot, "fsd", "typeDogma.yaml"), """
            27170:
              dogmaAttributes:
                - attributeID: 440
                  value: -2.0
              dogmaEffects:
                - effectID: 123
                  isDefault: false
            37160:
              dogmaAttributes:
                - attributeID: 2594
                  value: -2.0
                - attributeID: 2593
                  value: -20.0
            99999:
              dogmaAttributes:
                - attributeID: 1
                  value: 1.0
            """);

        var importer = new SdeDogmaImporter(db);
        Assert.Equal(1, importer.ImportImplants(_sdeRoot, TestContext.Current.CancellationToken));
        Assert.Equal(1, importer.ImportRigs(_sdeRoot, TestContext.Current.CancellationToken));

        using var readScope = db.AcquireReadOnly(DatabaseAlias.Ref);
        using (var cmd = readScope.CreateCommand("SELECT COUNT(*) FROM item_dogma WHERE type_id = 27170"))
        {
            Assert.Equal(1L, cmd.ExecuteScalar());
        }

        using (var cmd = readScope.CreateCommand("SELECT mat_bonus, time_bonus FROM structure_rigs WHERE type_id = 37160"))
        using (var reader = cmd.ExecuteReader())
        {
            Assert.True(reader.Read());
            Assert.Equal(-2.0, reader.GetDouble(0), 3);
            Assert.Equal(-20.0, reader.GetDouble(1), 3);
        }
    }
}
