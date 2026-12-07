using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Domain.Bom;
using Eve.Infrastructure.Ai.Tools;

namespace Eve.Infrastructure.Ai.Tools.Sources;

/// <summary>蓝图与 BOM 类工具。</summary>
/// <remarks>
/// BOM 展开**直接调 <see cref="BomExpander.WalkBom"/>**，不另写递归：
/// 那是 v2 领域层里已经和 v1 逐条对齐过的唯一实现（环处理、seen 模式、
/// 单轮产出为 0 时兜成 1 都已有测试），再写一份必然在某些边界上不同。
/// </remarks>
public sealed class BlueprintToolSource : IAiToolSource
{
    private readonly IBlueprintQuery _blueprints;
    private readonly IItemQuery _items;
    private readonly IBlueprintReader _reader;

    /// <summary>创建来源。</summary>
    /// <param name="blueprints">蓝图查询。</param>
    /// <param name="items">物品查询（取中文名）。</param>
    /// <param name="reader">BOM 展开用的配方读取器。</param>
    public BlueprintToolSource(
        IBlueprintQuery blueprints,
        IItemQuery items,
        IBlueprintReader reader)
    {
        ArgumentNullException.ThrowIfNull(blueprints);
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(reader);
        _blueprints = blueprints;
        _items = items;
        _reader = reader;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build() =>
    [
        new ToolSpec(
            "blueprint.materials",
            "某张蓝图的材料清单（单次运行的原始用量）。activity 可取 manufacturing / reaction / invention / copying。",
            MaterialsParams(),
            args => Materials(args),
            ToolSpec.DefaultMaxRows,
            ["blueprint.db.blueprint_materials", "ref.item"]),

        new ToolSpec(
            "bom.expand",
            "从成品递归展开完整材料树，给出总材料成本与叶子材料清单（购物清单）。用户问「做这个要买什么」时用。",
            BomParams(),
            args => Expand(args),
            120,
            ["blueprint.db", "mkt.market_prices"]),
    ];

    private static JsonObject MaterialsParams() => new()
    {
        ["type"] = "object",
        ["properties"] = new JsonObject
        {
            ["blueprint_type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            ["activity"] = new JsonObject
            {
                ["type"] = "string",
                ["enum"] = new JsonArray(
                    "manufacturing", "reaction", "invention", "copying",
                    "research_material", "research_time"),
            },
        },
        ["required"] = new JsonArray("blueprint_type_id"),
    };

    private static JsonObject BomParams() => new()
    {
        ["type"] = "object",
        ["properties"] = new JsonObject
        {
            ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            ["quantity"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            ["bp_me"] = new JsonObject { ["type"] = "integer", ["minimum"] = 0, ["maximum"] = 10 },
        },
        ["required"] = new JsonArray("type_id"),
    };

    /// <summary>某张蓝图的材料清单。</summary>
    private object Materials(IReadOnlyDictionary<string, object?> args)
    {
        var blueprintTypeId = (int)ToLong(args["blueprint_type_id"]);
        var activity = args.TryGetValue("activity", out var raw) && raw is string text
            ? text
            : "manufacturing";

        var recipe = _blueprints.FindByProduct(blueprintTypeId, activity);

        // 蓝图自己的材料清单不靠 FindByProduct（那是按产物反查），
        // 直接用 reader 拿 —— 两者语义不同：产物是「这蓝图能做什么」，
        // 材料是「做一次要什么」。
        var materials = _reader.Materials(blueprintTypeId, activity);

        return materials
            .Select(row => new
            {
                material_type_id = row.MaterialTypeId,
                name = ResolveName(row.MaterialTypeId),
                quantity = row.Quantity,
                wastefactor = row.Wastefactor,
            })
            .Cast<object>()
            .ToList();
    }

    /// <summary>递归展开 BOM。</summary>
    private object Expand(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var quantity = args.TryGetValue("quantity", out var qty) && qty is not null ? ToLong(qty) : 1;
        var me = args.TryGetValue("bp_me", out var meRaw) && meRaw is not null ? (int)ToLong(meRaw) : 0;

        // 只看叶子材料（购物清单口径）：中间产品自己会展开，
        // 把中间产品也算进采购清单会让用户买回一堆半成品。
        var leafTotals = new Dictionary<int, double>();
        var steps = 0;

        foreach (var step in BomExpander.WalkBom(_reader, typeId, quantity, me))
        {
            steps++;
            if (step.Blueprint is not null)
            {
                // 有配方 = 中间产品，不买。
                continue;
            }

            leafTotals.TryGetValue(step.TypeId, out var existing);
            leafTotals[step.TypeId] = existing + step.Qty;
        }

        var materials = leafTotals
            .OrderByDescending(pair => pair.Value)
            .ThenBy(pair => pair.Key)
            .Select(pair => new
            {
                type_id = pair.Key,
                name = ResolveName(pair.Key),
                quantity = Math.Ceiling(pair.Value),
            })
            .Cast<object>()
            .ToList();

        return new
        {
            root_type_id = typeId,
            root_name = ResolveName(typeId),
            quantity,
            bp_me = me,
            steps,
            leaf_count = materials.Count,
            // **不在这里算成本**：价格与 ME 的应用都在别处，
            // 在这里再算一遍会与蓝图页/库存页的算法分叉。
            materials,
        };
    }

    /// <summary>取中文名，回落英文名，再回落 id。</summary>
    private string ResolveName(int typeId)
    {
        var item = _items.Find(typeId);
        if (item is null)
        {
            return typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        if (!string.IsNullOrWhiteSpace(item.ZhName))
        {
            return item.ZhName;
        }

        return string.IsNullOrWhiteSpace(item.EnName)
            ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
            : item.EnName;
    }

    private static long ToLong(object? value) => value switch
    {
        long l => l,
        int i => i,
        double d => (long)d,
        _ => 0,
    };
}
