using System.Text.Json.Nodes;
using Eve.Application.Queries;
using Eve.Domain.Ai.Tools;
using Eve.Infrastructure.Ai.Tools;

namespace Eve.Infrastructure.Ai.Tools.Sources;

/// <summary>库存与蓝图类工具。</summary>
/// <remarks>
/// <para>
/// **复用 <see cref="IInventoryQuery"/> 而不是自己写 SQL**：那个查询层已经接真库并验证过，
/// 再写一份 SQL 等于把「机库归属」「数量口径」这些语义抄第二遍，
/// 两份迟早分叉，而分叉后模型给用户的数字会和界面上的不一致 —— 那种不一致最难解释。
/// </para>
/// <para>
/// 机库 id 用 <c>long</c>：v1 是 int，但 inventory_items.hangar_id 是 INTEGER（64 位）。
/// </para>
/// </remarks>
public sealed class InventoryToolSource : IAiToolSource
{
    private readonly IInventoryQuery _inventory;
    private readonly IItemQuery _items;

    /// <summary>创建来源。</summary>
    /// <param name="inventory">库存查询。</param>
    /// <param name="items">物品查询（取中文名）。</param>
    public InventoryToolSource(IInventoryQuery inventory, IItemQuery items)
    {
        ArgumentNullException.ThrowIfNull(inventory);
        ArgumentNullException.ThrowIfNull(items);
        _inventory = inventory;
        _items = items;
        Specs = Build();
    }

    /// <inheritdoc />
    /// <remarks>在构造函数里构建：Specs 需要引用实例方法，无法写成字段初始化器。</remarks>
    public IReadOnlyList<ToolSpec> Specs { get; }

    /// <summary>构建工具表。</summary>
    /// <returns>工具表。</returns>
    private List<ToolSpec> Build() =>
    [
        new ToolSpec(
            "inventory.stock",
            "某机库的库存清单（type_id / 名称 / 数量），按数量降序。用户问「我有什么」「哪个仓库的矿最多」时用。",
            HangarParams(),
            args => Stock(args),
            ToolSpec.DefaultMaxRows,
            ["user.db.inventory_items", "ref.item"]),

        new ToolSpec(
            "inventory.cost_map",
            "某机库每个物品的入库成本价。算个人利润率、判断「买了就亏」时用。",
            HangarOnlyParams(),
            args => CostMap(args),
            ToolSpec.DefaultMaxRows,
            ["user.db.inventory_items"]),
    ];

    private static JsonObject HangarOnlyParams() => new()
    {
        ["type"] = "object",
        ["properties"] = new JsonObject
        {
            ["hangar_id"] = new JsonObject { ["type"] = "integer", ["minimum"] = 1 },
        },
        ["required"] = new JsonArray("hangar_id"),
    };

    private static JsonObject HangarParams()
    {
        var schema = HangarOnlyParams();
        ((JsonObject)schema["properties"]!)["type_ids"] = new JsonObject
        {
            ["type"] = "array",
            ["items"] = new JsonObject { ["type"] = "integer" },
        };
        return schema;
    }

    /// <summary>某机库的库存清单。</summary>
    private object Stock(IReadOnlyDictionary<string, object?> args)
    {
        var hangarId = ToLong(args["hangar_id"]);
        var wanted = args.TryGetValue("type_ids", out var raw) && raw is IReadOnlyList<object?> ids
            ? ids.Select(ToLong).ToHashSet()
            : [];

        var rows = _inventory.ListAll()
            .Where(row => row.HangarId == hangarId)
            .Where(row => wanted.Count == 0 || wanted.Contains(row.TypeId))
            .GroupBy(row => row.TypeId)
            .Select(group => new
            {
                type_id = group.Key,
                // ItemName 可能是空串（库里有），空串要当没有而不是原样给模型。
                name = string.IsNullOrWhiteSpace(group.First().ItemName)
                    ? group.Key.ToString(System.Globalization.CultureInfo.InvariantCulture)
                    : group.First().ItemName,
                quantity = group.Sum(row => row.Quantity),
            })
            // 数量降序、同数量按 id 升序：与 v1 的排序一致，
            // 让「哪个最多」这个问题的答案稳定。
            .OrderByDescending(item => item.quantity)
            .ThenBy(item => item.type_id)
            .Cast<object>()
            .ToList();

        return rows;
    }

    /// <summary>某机库的入库成本价。</summary>
    private object CostMap(IReadOnlyDictionary<string, object?> args)
    {
        var hangarId = ToLong(args["hangar_id"]);

        return _inventory.ListAll()
            .Where(row => row.HangarId == hangarId && row.CostPrice is > 0)
            .GroupBy(row => row.TypeId)
            .Select(group => new
            {
                type_id = group.Key,
                name = string.IsNullOrWhiteSpace(group.First().ItemName)
                    ? group.Key.ToString(System.Globalization.CultureInfo.InvariantCulture)
                    : group.First().ItemName,
                // 先择出非空值再取 Max：直接 Max(row => row.CostPrice) 在
                // double? 上的行为依赖 LINQ 对 null 的处理，显式取值更可读也更稳。
                cost_price = group.Select(row => row.CostPrice ?? 0).Max(),
            })
            .OrderBy(item => item.type_id)
            .Cast<object>()
            .ToList();
    }

    /// <summary>把参数转成 long；校验层已经保证是整数。</summary>
    private static long ToLong(object? value) => value switch
    {
        long l => l,
        int i => i,
        double d => (long)d,
        _ => 0,
    };
}
