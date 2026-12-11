using System.Globalization;
using System.Text.Json;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;
using YamlDotNet.Core;
using YamlDotNet.Core.Events;

namespace Eve.Infrastructure.Sde;

/// <summary>流式读取 SDE <c>fsd/typeDogma.yaml</c>，写入植入体 (<c>ref.item_dogma</c>) 与建筑改装件 (<c>ref.structure_rigs</c>)。</summary>
public sealed class SdeDogmaImporter
{
    private const int MatBonusAttrId = 2594;
    private const int TimeBonusAttrId = 2593;

    private readonly EveDatabase _database;

    public SdeDogmaImporter(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <summary>从 typeDogma.yaml 导入工业/发明/采矿植入体属性到 <c>ref.item_dogma</c>。</summary>
    public int ImportImplants(string sdeRoot, CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = FindDogmaFile(sdeRoot);
        if (path is null)
        {
            return 0;
        }

        var targetIds = QueryTargetIds(
            "SELECT type_id FROM ref.item WHERE en_group_name IN ('Cyber Production', 'Cyber Science', 'Cyber Resource Processing')");
        if (targetIds.Count == 0)
        {
            return 0;
        }

        var parsed = ReadDogmaForTypes(path, targetIds, cancellationToken);
        if (parsed.Count == 0)
        {
            return 0;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);
        using var tx = scope.Connection.BeginTransaction();
        using var cmd = scope.CreateCommand(
            "INSERT INTO ref.item_dogma (type_id, dogma_attrs, dogma_effects, fetched_at) " +
            "VALUES ($id, $attrs, $effects, CURRENT_TIMESTAMP) " +
            "ON CONFLICT(type_id) DO UPDATE SET dogma_attrs = excluded.dogma_attrs, dogma_effects = excluded.dogma_effects, fetched_at = excluded.fetched_at");
        cmd.Transaction = tx;

        var pId = cmd.Parameters.Add("$id", SqliteType.Integer);
        var pAttrs = cmd.Parameters.Add("$attrs", SqliteType.Text);
        var pEffects = cmd.Parameters.Add("$effects", SqliteType.Text);
        cmd.Prepare();

        foreach (var (typeId, entry) in parsed)
        {
            cancellationToken.ThrowIfCancellationRequested();
            pId.Value = typeId;
            pAttrs.Value = JsonSerializer.Serialize(entry.Attributes.Select(a => new { attribute_id = a.AttributeId, value = a.Value }));
            pEffects.Value = JsonSerializer.Serialize(entry.Effects.Select(e => new { effect_id = e.EffectId, is_default = e.IsDefault }));
            cmd.ExecuteNonQuery();
        }

        tx.Commit();
        return parsed.Count;
    }

    /// <summary>从 typeDogma.yaml 导入建筑改装件加成到 <c>ref.structure_rigs</c>。</summary>
    public int ImportRigs(string sdeRoot, CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(sdeRoot);

        var path = FindDogmaFile(sdeRoot);
        if (path is null)
        {
            return 0;
        }

        var targetIds = QueryTargetIds(
            "SELECT type_id FROM ref.item WHERE group_id BETWEEN 1816 AND 1870 AND group_id NOT IN (1817, 1818)");
        if (targetIds.Count == 0)
        {
            return 0;
        }

        var parsed = ReadDogmaForTypes(path, targetIds, cancellationToken);
        if (parsed.Count == 0)
        {
            return 0;
        }

        using var scope = _database.Acquire(DatabaseAlias.Ref);
        using var tx = scope.Connection.BeginTransaction();
        using var cmd = scope.CreateCommand(
            "INSERT INTO ref.structure_rigs (type_id, mat_bonus, time_bonus, fetch_time) " +
            "VALUES ($id, $mat, $time, CURRENT_TIMESTAMP) " +
            "ON CONFLICT(type_id) DO UPDATE SET mat_bonus = excluded.mat_bonus, time_bonus = excluded.time_bonus, fetch_time = excluded.fetch_time");
        cmd.Transaction = tx;

        var pId = cmd.Parameters.Add("$id", SqliteType.Integer);
        var pMat = cmd.Parameters.Add("$mat", SqliteType.Real);
        var pTime = cmd.Parameters.Add("$time", SqliteType.Real);
        cmd.Prepare();

        foreach (var (typeId, entry) in parsed)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var matBonus = entry.Attributes.FirstOrDefault(a => a.AttributeId == MatBonusAttrId).Value;
            var timeBonus = entry.Attributes.FirstOrDefault(a => a.AttributeId == TimeBonusAttrId).Value;

            pId.Value = typeId;
            pMat.Value = matBonus;
            pTime.Value = timeBonus;
            cmd.ExecuteNonQuery();
        }

        tx.Commit();
        return parsed.Count;
    }

    private HashSet<int> QueryTargetIds(string sql)
    {
        var ids = new HashSet<int>();
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
        using var cmd = scope.CreateCommand(sql);
        using var reader = cmd.ExecuteReader();
        while (reader.Read())
        {
            ids.Add(reader.GetInt32(0));
        }

        return ids;
    }

    private static Dictionary<int, TypeDogmaEntry> ReadDogmaForTypes(
        string path,
        HashSet<int> targetIds,
        CancellationToken cancellationToken)
    {
        var result = new Dictionary<int, TypeDogmaEntry>();

        using var reader = new StreamReader(path);
        var parser = new Parser(reader);

        while (parser.MoveNext())
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (parser.Current is MappingStart)
            {
                break;
            }
        }

        if (parser.Current is not MappingStart)
        {
            return result;
        }

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            cancellationToken.ThrowIfCancellationRequested();

            if (parser.Current is not Scalar keyScalar
                || !int.TryParse(keyScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
            {
                if (parser.MoveNext())
                {
                    SkipNode(parser);
                }

                continue;
            }

            if (!parser.MoveNext())
            {
                break;
            }

            if (!targetIds.Contains(typeId) || parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            result[typeId] = ReadEntry(parser);
        }

        return result;
    }

    private static TypeDogmaEntry ReadEntry(IParser parser)
    {
        var attrs = new List<DogmaAttribute>();
        var effects = new List<DogmaEffect>();

        while (parser.MoveNext() && parser.Current is not MappingEnd)
        {
            if (parser.Current is not Scalar sectionKey)
            {
                SkipNode(parser);
                continue;
            }

            var sectionName = sectionKey.Value;
            if (!parser.MoveNext())
            {
                break;
            }

            if (string.Equals(sectionName, "dogmaAttributes", StringComparison.Ordinal))
            {
                ReadAttributes(parser, attrs);
            }
            else if (string.Equals(sectionName, "dogmaEffects", StringComparison.Ordinal))
            {
                ReadEffects(parser, effects);
            }
            else
            {
                SkipNode(parser);
            }
        }

        return new TypeDogmaEntry(attrs, effects);
    }

    private static void ReadAttributes(IParser parser, List<DogmaAttribute> target)
    {
        if (parser.Current is not SequenceStart)
        {
            SkipNode(parser);
            return;
        }

        while (parser.MoveNext() && parser.Current is not SequenceEnd)
        {
            if (parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            int? attributeId = null;
            double? value = null;

            while (parser.MoveNext() && parser.Current is not MappingEnd)
            {
                if (parser.Current is not Scalar fieldKey)
                {
                    SkipNode(parser);
                    continue;
                }

                var fieldName = fieldKey.Value;
                if (!parser.MoveNext())
                {
                    break;
                }

                if (parser.Current is not Scalar valScalar)
                {
                    SkipNode(parser);
                    continue;
                }

                if (string.Equals(fieldName, "attributeID", StringComparison.Ordinal)
                    && int.TryParse(valScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedId))
                {
                    attributeId = parsedId;
                }
                else if (string.Equals(fieldName, "value", StringComparison.Ordinal)
                         && double.TryParse(valScalar.Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var parsedVal))
                {
                    value = parsedVal;
                }
            }

            if (attributeId is { } id && value is { } v)
            {
                target.Add(new DogmaAttribute(id, v));
            }
        }
    }

    private static void ReadEffects(IParser parser, List<DogmaEffect> target)
    {
        if (parser.Current is not SequenceStart)
        {
            SkipNode(parser);
            return;
        }

        while (parser.MoveNext() && parser.Current is not SequenceEnd)
        {
            if (parser.Current is not MappingStart)
            {
                SkipNode(parser);
                continue;
            }

            int? effectId = null;
            bool isDefault = false;

            while (parser.MoveNext() && parser.Current is not MappingEnd)
            {
                if (parser.Current is not Scalar fieldKey)
                {
                    SkipNode(parser);
                    continue;
                }

                var fieldName = fieldKey.Value;
                if (!parser.MoveNext())
                {
                    break;
                }

                if (parser.Current is not Scalar valScalar)
                {
                    SkipNode(parser);
                    continue;
                }

                if (string.Equals(fieldName, "effectID", StringComparison.Ordinal)
                    && int.TryParse(valScalar.Value, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsedId))
                {
                    effectId = parsedId;
                }
                else if (string.Equals(fieldName, "isDefault", StringComparison.Ordinal)
                         && bool.TryParse(valScalar.Value, out var parsedDefault))
                {
                    isDefault = parsedDefault;
                }
            }

            if (effectId is { } id)
            {
                target.Add(new DogmaEffect(id, isDefault));
            }
        }
    }

    private static void SkipNode(IParser parser)
    {
        if (parser.Current is Scalar)
        {
            return;
        }

        if (parser.Current is not (MappingStart or SequenceStart))
        {
            return;
        }

        var depth = 1;
        while (depth > 0 && parser.MoveNext())
        {
            depth += parser.Current switch
            {
                MappingStart or SequenceStart => 1,
                MappingEnd or SequenceEnd => -1,
                _ => 0,
            };
        }
    }

    private static string? FindDogmaFile(string sdeRoot)
    {
        foreach (var candidate in new[]
        {
            Path.Combine(sdeRoot, "fsd", "typeDogma.yaml"),
            Path.Combine(sdeRoot, "typeDogma.yaml"),
        })
        {
            if (File.Exists(candidate))
            {
                return candidate;
            }
        }

        return null;
    }

    private readonly record struct DogmaAttribute(int AttributeId, double Value);

    private readonly record struct DogmaEffect(int EffectId, bool IsDefault);

    private sealed record TypeDogmaEntry(List<DogmaAttribute> Attributes, List<DogmaEffect> Effects);
}
