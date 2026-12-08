using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Analytics;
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
    private readonly IInventoryQuery? _inventory;

    /// <summary>创建来源。</summary>
    /// <param name="blueprints">蓝图查询。</param>
    /// <param name="items">物品查询（取中文名）。</param>
    /// <param name="reader">BOM 展开用的配方读取器。</param>
    /// <param name="inventory">库存查询；null 表示采购提案工具不可用。</param>
    public BlueprintToolSource(
        IBlueprintQuery blueprints,
        IItemQuery items,
        IBlueprintReader reader,
        IInventoryQuery? inventory = null)
    {
        ArgumentNullException.ThrowIfNull(blueprints);
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(reader);
        _blueprints = blueprints;
        _items = items;
        _reader = reader;
        _inventory = inventory;
        Specs = Build();
    }

    /// <inheritdoc />
    public IReadOnlyList<ToolSpec> Specs { get; }

    private List<ToolSpec> Build()
    {
        var specs = BaseSpecs();

        // 采购提案要算「还缺多少」，没有库存就只能给出「要买多少」——
        // 那是 bom.expand 已经回答的问题，所以没有库存时不注册这个工具。
        if (_inventory is not null)
        {
            specs.Add(PropseSpec());
        }

        return specs;
    }

    private List<ToolSpec> BaseSpecs() =>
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

    /// <summary>采购提案的规格（需要库存才能算缺口）。</summary>
    private ToolSpec PropseSpec() => new(
        "purchase.propose",
        "按 BOM 与机库库存生成采购清单：要买什么、各买多少。用户问「做这个还缺什么料」时用。",
        new JsonObject
        {
            ["type"] = "object",
            ["properties"] = new JsonObject
            {
                ["type_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["runs"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
                ["hangar_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
            },
            ["required"] = new JsonArray("type_id", "hangar_id"),
        },
        args => Propose(args),
        200,
        ["blueprint.db", "user.db.inventory_items", "mkt.market_prices"]);

    /// <summary>生成采购提案。</summary>
    private object Propose(IReadOnlyDictionary<string, object?> args)
    {
        var typeId = (int)ToLong(args["type_id"]);
        var runs = args.TryGetValue("runs", out var runsRaw) && runsRaw is not null
            ? Math.Max(1, (int)ToLong(runsRaw))
            : 1;
        var hangarId = ToLong(args["hangar_id"]);

        var stock = _inventory!.ListAll()
            .Where(row => row.HangarId == hangarId)
            .GroupBy(row => row.TypeId)
            .ToDictionary(group => group.Key, group => group.Sum(row => row.Quantity));

        // 与 bom.expand 用同一套叶子材料口径：有配方的节点是中间产品，自己不买。
        var leafTotals = new Dictionary<int, double>();
        foreach (var step in BomExpander.WalkBom(_reader, typeId, runs))
        {
            if (step.Blueprint is not null)
            {
                continue;
            }

            leafTotals.TryGetValue(step.TypeId, out var existing);
            leafTotals[step.TypeId] = existing + step.Qty;
        }

        var lines = new List<object>();
        double shortCount = 0;

        foreach (var (materialId, need) in leafTotals.OrderByDescending(pair => pair.Value))
        {
            // 需要量向上取整：材料只能整件买，买 3.2 件等于买 4 件。
            var needWhole = (long)Math.Ceiling(need);
            stock.TryGetValue(materialId, out var have);
            var shortfall = Math.Max(0, needWhole - have);

            if (shortfall == 0)
            {
                continue;
            }

            shortCount++;
            lines.Add(new
            {
                type_id = materialId,
                name = ResolveName(materialId),
                need = needWhole,
                have,
                shortfall,
            });
        }

        return new
        {
            type_id = typeId,
            root_name = ResolveName(typeId),
            runs,
            hangar_id = hangarId,
            material_kinds = leafTotals.Count,
            // 明确说这是「提案」而不是「已下采购单」：模型不该把它描述成已执行的动作。
            note = "这是采购建议，不会自动下单",
            shortage_kinds = shortCount,
            materials = lines,
        };
    }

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
