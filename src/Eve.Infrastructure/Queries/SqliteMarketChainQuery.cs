using Eve.Application.Queries;
using Eve.Domain.Bom;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Queries;

/// <summary>BOM 传导链的 SQLite 实现。</summary>
/// <remarks>
/// <para>
/// **必须自己遍历 BOM 而不能用 BomExpander.WalkBom**：那个函数产出的是
/// 扁平步骤（TypeId/Qty/Depth），**不告诉你每条边从哪个父项来**。
/// 而传导链的核心是「父项涨幅按成本占比分摊到子项」，没有父子边就无从算起。
/// </para>
/// <para>
/// 自建的递归只有二十来行，且只做一件事（记录边）；
/// 环检测与「产出兜成 1」这些 v1 对齐的细节仍复用领域层判断。
/// </para>
/// </remarks>
public sealed class SqliteMarketChainQuery : IMarketChainQuery
{
    /// <summary>涨跌窗口。</summary>
    public static readonly IReadOnlyList<int> ChangeWindows = [30, 90, 180];

    private const int MaxDepthLimit = 4;

    private readonly EveDatabase _database;
    private readonly IBlueprintReader _blueprints;
    private readonly IItemQuery _items;

    /// <summary>创建查询。</summary>
    /// <param name="database">连接工厂。</param>
    /// <param name="blueprints">蓝图读取（产品与材料）。</param>
    /// <param name="items">物品查询（取名字）。</param>
    public SqliteMarketChainQuery(
        EveDatabase database,
        IBlueprintReader blueprints,
        IItemQuery items)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(blueprints);
        ArgumentNullException.ThrowIfNull(items);
        _database = database;
        _blueprints = blueprints;
        _items = items;
    }

    /// <inheritdoc />
    public IReadOnlyList<MarketChainRow> Build(int typeId, int depth = 2, int regionId = 10000002)
    {
        // 夹到 [1,4]：层数深了行数指数增长，而 4 层已经覆盖绝大多数真实配方。
        var levels = Math.Clamp(depth, 1, MaxDepthLimit);

        // 1) 建边：父 → (子, 原始用量, 层)。
        //    **采集到 levels+1 层**：第 levels 层节点的成本占比要用到它们的孩子价。
        var edges = new List<(int Parent, int Child, double Qty, int Level)>();
        CollectEdges(typeId, 1, levels + 1, edges, []);

        // **同一 (父, 子) 只能有一条边**。
        //
        // BOM 是 DAG 不是树：像「强化碳纤维」这种共享材料会在一次展开里被走到十几次
        // （实测 Raven 的 DAG 里同一个节点出现 18 次）。不去重会有两个后果：
        //   ① 算占比时 known.ToDictionary 因重复 key 直接抛 ArgumentException —— 页面崩溃；
        //   ② 用量列显示的是「18 份重复量」而不是真实用量 —— 数字看起来正常，实际错了。
        //
        // 去重时**用量相加**：同一父项确实需要这么多份该材料，合计才是它真实的需求量。
        var merged = new Dictionary<(int Parent, int Child), (double Qty, int Level)>();
        foreach (var edge in edges)
        {
            var key = (edge.Parent, edge.Child);
            if (merged.TryGetValue(key, out var existing))
            {
                merged[key] = (existing.Qty + edge.Qty, Math.Min(existing.Level, edge.Level));
            }
            else
            {
                merged[key] = (edge.Qty, edge.Level);
            }
        }

        var visible = merged
            .Select(pair => (Parent: pair.Key.Parent, Child: pair.Key.Child, pair.Value.Qty, pair.Value.Level))
            .Where(edge => edge.Level <= levels)
            .ToList();

        if (visible.Count == 0)
        {
            return [];
        }

        var involved = new HashSet<int> { typeId };
        foreach (var edge in edges)
        {
            involved.Add(edge.Parent);
            involved.Add(edge.Child);
        }

        using var scope = _database.AcquireReadOnly(DatabaseAlias.Market, DatabaseAlias.Ref);

        // 2) 价格与涨跌。
        var quotes = new Dictionary<int, (double? Price, Dictionary<int, double?> Change)>();
        foreach (var id in involved)
        {
            quotes[id] = ReadQuote(scope, id, regionId);
        }

        // 3) 每个父项的成本占比。
        // **必须用去重后的 merged，不能用原始 edges**：
        // 用 edges 会让同一子项在一组里出现多次，ToDictionary 直接抛重复 key。
        var children = merged
            .Select(pair => (Parent: pair.Key.Parent, Child: pair.Key.Child, pair.Value.Qty, pair.Value.Level))
            .GroupBy(edge => edge.Parent)
            .ToDictionary(group => group.Key, group => group.ToList());

        var shares = new Dictionary<int, Dictionary<int, double>?>();
        foreach (var (parent, kids) in children)
        {
            Dictionary<int, double>? computed = null;
            var known = new List<(int Child, double Cost)>();
            var complete = true;

            foreach (var kid in kids)
            {
                var price = quotes.TryGetValue(kid.Child, out var quote) ? quote.Price : null;
                if (price is null)
                {
                    // **一个子项缺价就整组放弃**：按已知部分算占比，
                    // 会让缺价那项凭空变成 0%、其余项被放大，而用户看不出来。
                    complete = false;
                    break;
                }

                known.Add((kid.Child, kid.Qty * price.Value));
            }

            if (complete)
            {
                var total = known.Sum(item => item.Cost);
                if (total > 0)
                {
                    computed = known.ToDictionary(item => item.Child, item => item.Cost / total);
                }
            }

            shares[parent] = computed;
        }

        // 4) 未跟涨度：父项 30 天涨幅 − Σ(占比 × 子项 30 天涨幅)。
        var residuals = new Dictionary<int, double?>();
        foreach (var (parent, kids) in children)
        {
            var share = shares[parent];
            var parentChange = quotes.TryGetValue(parent, out var pq) ? pq.Change.GetValueOrDefault(30) : null;

            if (share is null || parentChange is null)
            {
                residuals[parent] = null;
                continue;
            }

            double weighted = 0;
            var usable = true;
            foreach (var kid in kids)
            {
                var childChange = quotes.TryGetValue(kid.Child, out var cq)
                    ? cq.Change.GetValueOrDefault(30)
                    : null;

                if (childChange is null || !share.TryGetValue(kid.Child, out var weight))
                {
                    usable = false;
                    break;
                }

                weighted += weight * childChange.Value;
            }

            residuals[parent] = usable ? Math.Round(parentChange.Value - weighted, 2) : null;
        }

        // 5) 按 typeId 去重（DAG 里同一材料会多次出现），保留最浅/最靠前的那次。
        var occurs = new Dictionary<int, int>();
        var rows = new Dictionary<int, MarketChainRow>();
        var rank = new Dictionary<int, int>();

        for (var index = 0; index < visible.Count; index++)
        {
            var edge = visible[index];
            occurs[edge.Child] = occurs.GetValueOrDefault(edge.Child) + 1;
            rank.TryAdd(edge.Child, index);

            // 已有更浅、或同层但更靠前的出现 → 保留旧的。
            if (rows.TryGetValue(edge.Child, out var previous)
                && (previous.Level < edge.Level
                    || (previous.Level == edge.Level && previous.ParentTypeId <= edge.Parent)))
            {
                continue;
            }

            var share = shares.GetValueOrDefault(edge.Parent);
            var quote = quotes.GetValueOrDefault(edge.Child);

            rows[edge.Child] = new MarketChainRow(
                edge.Level,
                edge.Parent,
                edge.Child,
                ResolveName(edge.Child),
                edge.Qty,
                quote.Price,
                share is not null && share.TryGetValue(edge.Child, out var s) ? Math.Round(s, 4) : null,
                quote.Change.GetValueOrDefault(30),
                quote.Change.GetValueOrDefault(90),
                quote.Change.GetValueOrDefault(180),
                residuals.GetValueOrDefault(edge.Parent),
                occurs[edge.Child]);
        }

        // 展示顺序：先按层级，再按首次出现位置。
        return rows.Values
            .OrderBy(row => row.Level)
            .ThenBy(row => rank.GetValueOrDefault(row.TypeId))
            .Select(row => row with { Occurs = occurs.GetValueOrDefault(row.TypeId, 1) })
            .ToList();
    }

    /// <summary>递归收集父子边。</summary>
    /// <remarks>
    /// **参数是产物 id，不是蓝图 id**：传导链的每一行描述的是「产物用掉什么材料」。
    /// 内部要先经 <c>Product</c> 把产物映射到蓝图 —— 同一产物可能挂多张蓝图
    /// （v1 注释实测：制造 4 个、反应 1 个），直接拿产物 id 当蓝图 id 去查材料会返回空，
    /// 表现为「整棵树一行都没有」。
    /// </remarks>
    private void CollectEdges(
        int productTypeId,
        int level,
        int maxLevel,
        List<(int Parent, int Child, double Qty, int Level)> edges,
        HashSet<int> path)
    {
        if (level > maxLevel || !path.Add(productTypeId))
        {
            return;
        }

        try
        {
            // manufacturing 优先，取不到退回 reaction（v1 口径）。
            var blueprint = _blueprints.Product(productTypeId, "manufacturing")
                ?? _blueprints.Product(productTypeId, "reaction");

            if (blueprint is not { } product)
            {
                return;
            }

            var activity = _blueprints.Product(productTypeId, "manufacturing") is not null
                ? "manufacturing"
                : "reaction";

            foreach (var material in _blueprints.Materials(product.BlueprintTypeId, activity))
            {
                // **用原始用量（Quantity），不是已含 ME 损耗的量**：
                // 传导链要回答「配方结构怎么走」，含损耗的量会让占比随 ME 变化，
                // 而占比应当是配方本身的性质。
                edges.Add((productTypeId, material.MaterialTypeId, material.Quantity, level));
                CollectEdges(material.MaterialTypeId, level + 1, maxLevel, edges, path);
            }
        }
        finally
        {
            path.Remove(productTypeId);
        }
    }

    /// <summary>读一个物品的现价与各窗口涨跌。</summary>
    private static (double? Price, Dictionary<int, double?> Change) ReadQuote(
        EveConnectionScope scope,
        int typeId,
        int regionId)
    {
        var change = new Dictionary<int, double?>();
        double? latest = null;

        using (var command = scope.CreateCommand(HistorySql))
        {
            command.Parameters.AddWithValue("$type", typeId);
            command.Parameters.AddWithValue("$region", regionId);

            // 取最近 181 天，按日期降序 —— 后面按窗口自行找基准点。
            var points = new List<(string Date, double Price)>();
            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                points.Add((reader.GetString(0), reader.GetDouble(1)));
            }

            if (points.Count > 0)
            {
                latest = Math.Round(points[0].Price, 2);
                var today = DateOnly.ParseExact(
                    points[0].Date, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture);

                foreach (var window in ChangeWindows)
                {
                    // 基准点 = 窗口起点当天或之后最早的一条；找不到就给 null，
                    // 不拿「最老的一条」顶替 —— 那会把 30 天涨幅算成 180 天的。
                    var cutoff = today.AddDays(-window);
                    var baseline = points
                        .Where(point => DateOnly.ParseExact(
                            point.Date, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture) <= cutoff)
                        .OrderByDescending(point => point.Date, StringComparer.Ordinal)
                        .FirstOrDefault();

                    change[window] = baseline.Price > 0 && latest is { } current
                        ? Math.Round((current - baseline.Price) / baseline.Price * 100.0, 2)
                        : null;
                }
            }
        }

        return (latest, change);
    }

    private string ResolveName(int typeId)
    {
        var item = _items.Find(typeId);
        if (item is null)
        {
            return typeId.ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        return string.IsNullOrWhiteSpace(item.ZhName)
            ? (string.IsNullOrWhiteSpace(item.EnName)
                ? typeId.ToString(System.Globalization.CultureInfo.InvariantCulture)
                : item.EnName)
            : item.ZhName;
    }

    private const string HistorySql =
        "SELECT date, average FROM mkt.price_history " +
        "WHERE type_id = $type AND region_id = $region " +
        "ORDER BY date DESC LIMIT 181";
}
