using System.Globalization;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using YamlDotNet.RepresentationModel;

namespace Eve.Infrastructure.Sde;

/// <summary>把 SDE 的 universe/ 目录树导入 ref 库的 region / constellation / solar_system。</summary>
/// <remarks>
/// <para>
/// 目录层级本身就是数据：
/// <c>universe/eve/{区域名}/region.yaml</c> → regionID；
/// <c>{星座名}/constellation.yaml</c> → constellationID；
/// <c>{系统名}/solarsystem.yaml</c> → solarSystemID + security。
/// **注意目录名是名称不是 id**，id 在各自文件里。
/// </para>
/// <para>
/// **星系名不在 solarsystem.yaml 里**：它只给 <c>solarSystemNameID</c>，
/// 真正的名字要去 <c>bsd/invNames.yaml</c> 按 id 索引。只读 solarsystem.yaml
/// 会得到一堆没有名字的星系。
/// </para>
/// <para>
/// **总共 5432 个 solarsystem.yaml**，每个都是独立小文件 —— 必须走目录遍历，
/// 而且不能把整棵树读进内存后再说（那会是几万个对象）。
/// </para>
/// </remarks>
public sealed class SdeMapImporter
{
    /// <summary>每批写入条数。</summary>
    public const int BatchSize = 2000;

    private readonly EveDatabase _database;

    /// <summary>创建导入器。</summary>
    /// <param name="database">连接工厂。ref 库需要可写。</param>
    public SdeMapImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>导入地图数据。</summary>
    /// <param name="sdeRoot">解压后的 SDE 根目录。</param>
    /// <param name="progress">进度回调；可选。</param>
    /// <param name="cancellationToken">取消标记。</param>
    /// <returns>导入统计。</returns>
    /// <remarks>副作用：写 ref 库的三张地图表。</remarks>
    public SdeMapImportResult Import(
        string sdeRoot,
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var universeRoot = Path.Combine(sdeRoot, DirUniverse);
        if (!Directory.Exists(universeRoot))
        {
            return SdeMapImportResult.Empty;
        }

        var regions = new List<RegionRow>();
        var constellations = new List<ConstellationRow>();
        var systems = new List<SystemRow>();

        // **必须遍历 universe/ 下所有一级目录，不能只走 eve**。
        //
        // 实测本版 SDE：universe/ 下有 6 个目录
        //   eve(5,432) / wormhole(2,604) / abyssal(200) / void(200) / hidden / landmarks
        // 合计 8,437 个 solarsystem.yaml。只走 eve 会丢掉 3,005 个星系
        //（虫洞 J 空间、深渊空间、void 空间全部没有）。
        //
        // 这 6 个目录的层级完全一致：{区域}/{星座}/{星系}/solarsystem.yaml，
        // 差别只在根目录名（abyssal 的区域目录是纯数字，wormhole 的是 A-R00001 这类名字）。
        //
        // v1 的 load_universe_geo 就是遍历 universe/ 全路径的，只写 eve 是移植时的丢失。
        var regionDirs = Directory
            .EnumerateDirectories(universeRoot)
            .SelectMany(root => Directory.EnumerateDirectories(root))
            .ToList();

        foreach (var regionDir in regionDirs)
        {
            cancellationToken.ThrowIfCancellationRequested();

            var regionId = ReadScalarInt(Path.Combine(regionDir, RegionFile), KeyRegionId);
            if (regionId is null)
            {
                continue;
            }

            // **区域名不能用目录名**：SDE 的目录名把空格去掉了
            //（The Forge → TheForge、Vale of the Silent → ValeoftheSilent），
            // 直接用会得到「TheForge」这种给用户看的坏名字。
            //
            // **也不能用 region.yaml 的 nameID**：那个 id（如 267686）不在 invNames 里。
            // 实测 invNames 的键就是 regionID 本身（itemID=10000002 → The Forge）。
            // 规律与星系一致：地图实体的名字都用**实体自己的 id** 去 invNames 查。
            regions.Add(new RegionRow(regionId.Value));

            foreach (var constellationDir in Directory.EnumerateDirectories(regionDir))
            {
                cancellationToken.ThrowIfCancellationRequested();

                var constellationId = ReadScalarInt(
                    Path.Combine(constellationDir, ConstellationFile), KeyConstellationId);
                if (constellationId is null)
                {
                    continue;
                }

                // 星座名同理：用 constellationId 本身去 invNames 查。
                constellations.Add(new ConstellationRow(constellationId.Value, regionId.Value));

                foreach (var systemDir in Directory.EnumerateDirectories(constellationDir))
                {
                    cancellationToken.ThrowIfCancellationRequested();

                    var systemPath = Path.Combine(systemDir, SystemFile);
                    if (!File.Exists(systemPath))
                    {
                        continue;
                    }

                    if (ReadSystem(systemPath) is { } system)
                    {
                        systems.Add(system with
                        {
                            RegionId = regionId.Value,
                            ConstellationId = constellationId.Value,
                        });
                    }
                }
            }
        }

        var names = ReadNames(Path.Combine(sdeRoot, DirBsd, NamesFile), cancellationToken);

        using var scope = _database.Acquire(DatabaseAlias.Ref);
        Execute(scope, "PRAGMA synchronous = NORMAL; PRAGMA temp_store = MEMORY;");

        WriteRegions(scope, regions, names, cancellationToken);
        WriteConstellations(scope, constellations, names, cancellationToken);
        WriteSystems(scope, systems, names, cancellationToken);

        progress?.Report(1.0);
        return new SdeMapImportResult(regions.Count, constellations.Count, systems.Count, names.Count);
    }

    /// <summary>读一个 solarsystem.yaml 得到 id / security / nameID。</summary>
    private static SystemRow? ReadSystem(string path)
    {
        YamlMappingNode body;
        try
        {
            using var reader = new StreamReader(path);
            var yaml = new YamlStream();
            yaml.Load(reader);

            if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode root)
            {
                return null;
            }

            body = root;
        }
        catch (IOException)
        {
            // 单个文件读不了不该让整个导入失败。
            return null;
        }
        catch (YamlDotNet.Core.YamlException)
        {
            return null;
        }

        var systemId = ReadInt(body, KeySolarSystemId);
        if (systemId is null)
        {
            return null;
        }

        return new SystemRow(
            systemId.Value,
            ReadInt(body, KeySolarSystemNameId),
            ReadDouble(body, KeySecurity) ?? 0.0,
            RegionId: 0,
            ConstellationId: 0);
    }

    /// <summary>读 scatter 文件里只有一个标量的情形（region.yaml 等）。</summary>
    private static int? ReadScalarInt(string path, string key)
    {
        if (!File.Exists(path))
        {
            return null;
        }

        try
        {
            using var reader = new StreamReader(path);
            var yaml = new YamlStream();
            yaml.Load(reader);

            return yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlMappingNode root
                ? null
                : ReadInt(root, key);
        }
        catch (IOException)
        {
            return null;
        }
        catch (YamlDotNet.Core.YamlException)
        {
            return null;
        }
    }

    /// <summary>读 bsd/invNames.yaml（顶层列表）得到 id → 名字。</summary>
    private static Dictionary<int, string> ReadNames(string path, CancellationToken cancellationToken)
    {
        var result = new Dictionary<int, string>();
        if (!File.Exists(path))
        {
            return result;
        }

        using var reader = new StreamReader(path);
        var yaml = new YamlStream();
        yaml.Load(reader);

        if (yaml.Documents.Count == 0 || yaml.Documents[0].RootNode is not YamlSequenceNode root)
        {
            return result;
        }

        foreach (var node in root.Children)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (node is YamlMappingNode body && ReadInt(body, KeyItemId) is { } id)
            {
                var name = ReadString(body, KeyItemName);
                if (!string.IsNullOrWhiteSpace(name))
                {
                    result[id] = name;
                }
            }
        }

        return result;
    }

    private static void WriteRegions(
        EveConnectionScope scope,
        IReadOnlyList<RegionRow> rows,
        IReadOnlyDictionary<int, string> names,
        CancellationToken cancellationToken)
    {
        Execute(scope, SqlDeleteRegions);
        if (rows.Count == 0)
        {
            return;
        }

        using var command = scope.CreateCommand(SqlInsertRegion);
        var pA = command.Parameters.Add(ParamA, SqliteType.Integer);
        var pB = command.Parameters.Add(ParamB, SqliteType.Text);
        command.Prepare();

        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();
            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                pA.Value = rows[i].RegionId;
                pB.Value = Lookup(names, rows[i].RegionId);
                command.ExecuteNonQuery();
            }

            transaction.Commit();
        }
    }

    private static void WriteConstellations(
        EveConnectionScope scope,
        IReadOnlyList<ConstellationRow> rows,
        IReadOnlyDictionary<int, string> names,
        CancellationToken cancellationToken)
    {
        Execute(scope, SqlDeleteConstellations);
        if (rows.Count == 0)
        {
            return;
        }

        using var command = scope.CreateCommand(SqlInsertConstellation);
        var pA = command.Parameters.Add(ParamA, SqliteType.Integer);
        var pB = command.Parameters.Add(ParamB, SqliteType.Text);
        var pC = command.Parameters.Add(ParamC, SqliteType.Integer);
        command.Prepare();

        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();
            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                pA.Value = rows[i].ConstellationId;
                pB.Value = Lookup(names, rows[i].ConstellationId);
                pC.Value = rows[i].RegionId;
                command.ExecuteNonQuery();
            }

            transaction.Commit();
        }
    }

    private static void WriteSystems(
        EveConnectionScope scope,
        IReadOnlyList<SystemRow> rows,
        IReadOnlyDictionary<int, string> names,
        CancellationToken cancellationToken)
    {
        if (rows.Count == 0)
        {
            return;
        }

        using var command = scope.CreateCommand(SqlInsertSystem);
        var pA = command.Parameters.Add(ParamA, SqliteType.Integer);
        var pB = command.Parameters.Add(ParamB, SqliteType.Text);
        var pC = command.Parameters.Add(ParamC, SqliteType.Integer);
        var pD = command.Parameters.Add(ParamD, SqliteType.Integer);
        var pE = command.Parameters.Add(ParamE, SqliteType.Real);
        command.Prepare();

        for (var offset = 0; offset < rows.Count; offset += BatchSize)
        {
            cancellationToken.ThrowIfCancellationRequested();
            using var transaction = scope.Connection.BeginTransaction();
            command.Transaction = transaction;
            var end = Math.Min(offset + BatchSize, rows.Count);

            for (var i = offset; i < end; i++)
            {
                var row = rows[i];
                var name = names.TryGetValue(row.SystemId, out var found) ? found : string.Empty;

                pA.Value = row.SystemId;
                pB.Value = name;
                pC.Value = row.RegionId;
                pD.Value = row.ConstellationId;
                pE.Value = row.Security;
                command.ExecuteNonQuery();
            }

            transaction.Commit();
        }
    }

    /// <summary>按实体 id 取名字；取不到返回空串。</summary>
    /// <remarks>
    /// **地图实体的名字都用实体自己的 id 去 invNames 查**（实测：region 10000002、
    /// constellation 20000001、system 30000142 都是这个规律）。
    /// 别用 region.yaml / constellation.yaml 里的 nameID —— 那些 id 不在 invNames 里。
    /// 不用 id 字符串顶替：假名字会让用户以为数据坏了，空名至少看得出缺数据。
    /// </remarks>
    private static string Lookup(IReadOnlyDictionary<int, string> names, int entityId)
        => names.TryGetValue(entityId, out var found) ? found : string.Empty;

    private static void Execute(EveConnectionScope scope, string sql)
    {
        using var command = scope.CreateCommand(sql);
        command.ExecuteNonQuery();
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

    private static double? ReadDouble(YamlMappingNode body, string key)
    {
        var text = ReadString(body, key);
        return double.TryParse(text, NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
            ? value
            : null;
    }

    private const string DirUniverse = "universe";
    private const string DirEve = "eve";
    private const string DirBsd = "bsd";
    private const string RegionFile = "region.yaml";
    private const string ConstellationFile = "constellation.yaml";
    private const string SystemFile = "solarsystem.yaml";
    private const string NamesFile = "invNames.yaml";
    private const string KeyRegionId = "regionID";
    private const string KeyConstellationId = "constellationID";
    private const string KeySolarSystemId = "solarSystemID";
    private const string KeySolarSystemNameId = "solarSystemNameID";
    private const string KeySecurity = "security";
    private const string KeyNameId = "nameID";
    private const string KeyItemId = "itemID";
    private const string KeyItemName = "itemName";
    private const string ParamA = "$a";
    private const string ParamB = "$b";
    private const string ParamC = "$c";
    private const string ParamD = "$d";
    private const string ParamE = "$e";
    private const string SqlDeleteRegions = "DELETE FROM ref.region";
    private const string SqlDeleteConstellations = "DELETE FROM ref.constellation";
    private const string SqlInsertRegion =
        "INSERT OR REPLACE INTO ref.region (region_id, region_name) VALUES ($a, $b)";
    private const string SqlInsertConstellation =
        "INSERT OR REPLACE INTO ref.constellation (constellation_id, constellation_name, region_id) " +
        "VALUES ($a, $b, $c)";
    private const string SqlInsertSystem =
        "INSERT OR REPLACE INTO ref.solar_system " +
        "(solar_system_id, solar_system_name, region_id, constellation_id, security) " +
        "VALUES ($a, $b, $c, $d, $e)";

    private readonly record struct RegionRow(int RegionId);

    private readonly record struct ConstellationRow(int ConstellationId, int RegionId);

    private readonly record struct SystemRow(
        int SystemId,
        int? NameId,
        double Security,
        int RegionId,
        int ConstellationId);
}

/// <summary>地图导入的统计。</summary>
/// <param name="Regions">区域数。</param>
/// <param name="Constellations">星座数。</param>
/// <param name="Systems">星系文件数。</param>
/// <param name="Names">invNames 条目数。</param>
public sealed record SdeMapImportResult(int Regions, int Constellations, int Systems, int Names)
{
    /// <summary>没有导入任何数据。</summary>
    public static SdeMapImportResult Empty { get; } = new(0, 0, 0, 0);
}
