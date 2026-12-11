using System.Globalization;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的 bsd/staStations.yaml 导入 ref 库的 station 表。</summary>
/// <remarks>
/// <para>
/// **数据源是 <c>bsd/staStations.yaml</c> 而不是 <c>fsd/</c>**：SDE 把 NPC 空间站放在
/// BSD（按 id 索引的静态数据）目录，fsd 下只有 stationOperations / stationServices 这类
/// 附属表。找错目录会得到「找不到文件」，而它不会报错 —— 只是导入 0 条。
/// </para>
/// <para>
/// 该文件是**顶层列表**（<c>- stationID: ...</c>），不是 id→属性 的映射，
/// 所以解析路径与 types.yaml 那类完全不同。
/// </para>
/// <para>
/// **每批提交**：与其它导入器一致，单事务持锁数秒会让并行初始化撞 database is locked。
/// </para>
/// </remarks>
public sealed class SdeStationImporter
{
    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 2000;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。ref 库需要可写。</param>
    public SdeStationImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>导入空间站。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>写入条数。</returns>
    /// <remarks>副作用：写 ref 库的 station 表。</remarks>
    public int Import(
        string sdeRoot,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = Path.Combine(sdeRoot, DirBsd, StationsFile);
        if (!File.Exists(path))
        {
            return 0;
        }

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlSequenceNode root)
        {
            return 0;
        }

        var rows = new List<Row>();

        foreach (var node in root.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (node is not YamlMappingNode body
                || ReadInt(body, KeyStationId) is not { } stationId)
            {
                continue;
            }

            rows.Add(new Row(
                stationId,
                ReadString(body, KeyStationName) ?? string.Empty,
                ReadInt(body, KeySolarSystemId),
                ReadInt(body, KeyOperationId),
                ReadInt(body, KeyStationTypeId),
                ReadInt(body, KeyCorporationId)));
        }

        if (rows.Count == 0)
        {
            return 0;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);
        using (var pragma = scope.CreateCommand("PRAGMA synchronous = NORMAL; PRAGMA temp_store = MEMORY;"))
        {
            pragma.ExecuteNonQuery();
        }

        using var command = scope.CreateCommand(InsertSql);
        var pStationId = command.Parameters.Add(ParamStationId, SqliteType.Integer);
        var pStationName = command.Parameters.Add(ParamStationName, SqliteType.Text);
        var pSolarSystemId = command.Parameters.Add(ParamSolarSystemId, SqliteType.Integer);
        var pOperationId = command.Parameters.Add(ParamOperationId, SqliteType.Integer);
        var pStationTypeId = command.Parameters.Add(ParamStationTypeId, SqliteType.Integer);
        var pCorporationId = command.Parameters.Add(ParamCorporationId, SqliteType.Integer);
        command.Prepare();

        // 用 INSERT OR REPLACE 而不是先清表：station_id 是主键，
        // 重复导入自然覆盖；先清表会在中途失败时留下空表。
        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();

            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                var row = rows[i];
                pStationId.Value = row.StationId;
                pStationName.Value = row.StationName;
                pSolarSystemId.Value = (object?)row.SolarSystemId ?? DBNull.Value;
                pOperationId.Value = (object?)row.OperationId ?? DBNull.Value;
                pStationTypeId.Value = (object?)row.StationTypeId ?? DBNull.Value;
                pCorporationId.Value = (object?)row.CorporationId ?? DBNull.Value;
                command.ExecuteNonQuery();
            }

            transaction.Commit();
            progress?.Report((double)end / rows.Count);
        }

        return rows.Count;
    }

    private static string? ReadString(YamlMappingNode body, string key)
        => body.Children.TryGetValue(new YamlScalarNode(key), out var node)
            && node is YamlScalarNode scalar
            ? scalar.Value
            : null;

    private static int? ReadInt(YamlMappingNode body, string key)
    {
        var text = ReadString(body, key);
        return int.TryParse(text, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private const string DirBsd = "bsd";
    private const string StationsFile = "staStations.yaml";
    private const string KeyStationId = "stationID";
    private const string KeyStationName = "stationName";
    private const string KeySolarSystemId = "solarSystemID";
    private const string KeyOperationId = "operationID";
    private const string KeyStationTypeId = "stationTypeID";
    private const string KeyCorporationId = "corporationID";
    private const string ParamStationId = "$a";
    private const string ParamStationName = "$b";
    private const string ParamSolarSystemId = "$c";
    private const string ParamOperationId = "$d";
    private const string ParamStationTypeId = "$e";
    private const string ParamCorporationId = "$f";
    private const string InsertSql =
        "INSERT OR REPLACE INTO ref.station " +
        "(station_id, station_name, solar_system_id, operation_id, station_type_id, corporation_id) " +
        "VALUES ($a, $b, $c, $d, $e, $f)";

    /// <summary>一行空间站。</summary>
    private readonly record struct Row(
        int StationId,
        string StationName,
        int? SolarSystemId,
        int? OperationId,
        int? StationTypeId,
        int? CorporationId);
}
