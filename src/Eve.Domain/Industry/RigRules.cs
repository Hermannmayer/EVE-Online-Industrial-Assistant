// 蓝图产物 → 结构改装件（rig）适用类别映射，映射数据与判定口径与 v1 domain/rigs.py 逐条对齐。
namespace Eve.Domain.Industry;

/// <summary>
/// 把 SDE 产物的 category_id / group_id 映射到 rig 制造类别 key，并判定某类 rig 是否作用于某类产物。
/// 纯函数，无 DB / 缓存 / IO。映射不到一律返回 null（不猜、不默认加成）。
/// </summary>
public static class RigRules
{
    /// <summary>舰船（category 6）group_id → rig 制造类别 key。</summary>
    private static readonly IReadOnlyDictionary<int, string> ShipRigCategoryByGroup = new Dictionary<int, string>
    {
        [25] = "basic_small_ship",        // Frigate
        [420] = "basic_small_ship",       // Destroyer
        [31] = "basic_small_ship",        // Shuttle
        [237] = "basic_small_ship",       // Corvette
        [26] = "basic_medium_ship",       // Cruiser
        [419] = "basic_medium_ship",      // Combat Battlecruiser
        [1201] = "basic_medium_ship",     // Attack Battlecruiser
        [28] = "basic_medium_ship",       // Hauler
        [463] = "basic_medium_ship",      // Mining Barge
        [27] = "basic_large_ship",        // Battleship
        [513] = "basic_large_ship",       // Freighter
        [941] = "basic_large_ship",       // Industrial Command Ship
        [324] = "advanced_small_ship",    // Assault Frigate
        [831] = "advanced_small_ship",    // Interceptor
        [830] = "advanced_small_ship",    // Covert Ops
        [834] = "advanced_small_ship",    // Stealth Bomber
        [893] = "advanced_small_ship",    // Electronic Attack Ship
        [1527] = "advanced_small_ship",   // Logistics Frigate
        [541] = "advanced_small_ship",    // Interdictor
        [1534] = "advanced_small_ship",   // Command Destroyer
        [1305] = "advanced_small_ship",   // Tactical Destroyer
        [358] = "advanced_medium_ship",   // Heavy Assault Cruiser
        [894] = "advanced_medium_ship",   // Heavy Interdiction Cruiser
        [906] = "advanced_medium_ship",   // Combat Recon Ship
        [833] = "advanced_medium_ship",   // Force Recon Ship
        [832] = "advanced_medium_ship",   // Logistics
        [540] = "advanced_medium_ship",   // Command Ship
        [963] = "advanced_medium_ship",   // Strategic Cruiser
        [543] = "advanced_medium_ship",   // Exhumer
        [380] = "advanced_medium_ship",   // Deep Space Transport
        [1202] = "advanced_medium_ship",  // Blockade Runner
        [898] = "advanced_large_ship",    // Black Ops
        [900] = "advanced_large_ship",    // Marauder
        [902] = "advanced_large_ship",    // Jump Freighter
        [485] = "capital_ship",           // Dreadnought
        [4594] = "capital_ship",          // Lancer Dreadnought
        [547] = "capital_ship",           // Carrier
        [659] = "capital_ship",           // Supercarrier
        [1538] = "capital_ship",          // Force Auxiliary
        [30] = "capital_ship",            // Titan
        [883] = "capital_ship",           // Capital Industrial Ship
    };

    /// <summary>组件（category 17）group_id → rig 制造类别 key。</summary>
    private static readonly IReadOnlyDictionary<int, string> ComponentRigCategoryByGroup = new Dictionary<int, string>
    {
        [873] = "basic_capital_component",  // Capital Construction Components
        [913] = "advanced_component",       // Advanced Capital Construction Components
        [536] = "structure",                // Structure Components
        [332] = "advanced_component",       // Tool
        [716] = "advanced_component",       // Data Interfaces
        [964] = "advanced_component",       // Hybrid Tech Components
    };

    /// <summary>非舰船/非组件：类别级默认 rig 制造类别 key。</summary>
    private static readonly IReadOnlyDictionary<int, string> RigCategoryByCategoryId = new Dictionary<int, string>
    {
        [7] = "equipment",          // Module
        [8] = "ammunition",         // Charge
        [18] = "drone_fighter",     // Drone
        [20] = "equipment",         // Implant
        [22] = "equipment",         // Deployable
        [23] = "structure",         // Starbase
        [32] = "advanced_medium",   // Subsystem
        [65] = "structure",         // Structure
        [66] = "structure",         // Structure Module
        [87] = "drone_fighter",     // Fighter
    };

    /// <summary>需要按 group 细分的类别，优先于类别级默认值。</summary>
    private static readonly IReadOnlyDictionary<int, string> SpecialGroupRigCategory = new Dictionary<int, string>
    {
        [1136] = "structure",   // Fuel Block
        [12] = "equipment",     // Cargo Container
        [448] = "equipment",    // Audit Log Secure Container
        [340] = "equipment",    // Secure Cargo Container
        [649] = "equipment",    // Freight Container
    };

    /// <summary>宽口径 rig 类别 → 它能覆盖的细分产品类别（XL-Set 多为跨类合并）。</summary>
    private static readonly IReadOnlyDictionary<string, IReadOnlySet<string>> BroadRigCategories =
        new Dictionary<string, IReadOnlySet<string>>(StringComparer.Ordinal)
        {
            ["equipment_consumable"] = new HashSet<string>(StringComparer.Ordinal) { "equipment", "ammunition" },
            ["ship"] = new HashSet<string>(ShipRigCategoryByGroup.Values, StringComparer.Ordinal),
            ["structure_component"] = new HashSet<string>(StringComparer.Ordinal) { "structure", "advanced_component", "basic_capital_component" },
        };

    /// <summary>本模块给不出映射的产物类别（调用方应退回旧行为，不按类别筛）。</summary>
    public static readonly IReadOnlyList<int> UncoveredProductCategoryIds = new[] { 2, 4, 5, 25, 39, 40, 46, 63 };

    /// <summary>SDE 产物（category_id, group_id）→ rig 制造类别 key。</summary>
    /// <param name="categoryId">SDE 类别 id；null 按 0 处理。</param>
    /// <param name="groupId">SDE 组 id；null 按 0 处理。</param>
    /// <returns>rig 制造类别 key；映射不到返回 null（表示没有可对应的改件，调用方应退回不按类别筛）。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string? RigCategoryForProduct(int? categoryId, int? groupId)
    {
        var cid = categoryId ?? 0;
        var gid = groupId ?? 0;
        if (cid == 6)
        {
            return ShipRigCategoryByGroup.TryGetValue(gid, out var ship) ? ship : null;
        }

        if (cid == 17)
        {
            return ComponentRigCategoryByGroup.TryGetValue(gid, out var component) ? component : null;
        }

        if (SpecialGroupRigCategory.TryGetValue(gid, out var special))
        {
            return special;
        }

        return RigCategoryByCategoryId.TryGetValue(cid, out var byCategory) ? byCategory : null;
    }

    /// <summary>某类 rig 是否作用于某类产物（含 XL 宽口径 rig）。</summary>
    /// <param name="rigCategory">rig 的制造类别 key；null/空串返回 false。</param>
    /// <param name="productCategory">产物的制造类别 key（<see cref="RigCategoryForProduct"/> 的返回值）；null/空串返回 false。</param>
    /// <returns>同类或落在该 rig 的宽口径覆盖集内时为 true，否则 false。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static bool RigCategoryApplies(string? rigCategory, string? productCategory)
    {
        if (string.IsNullOrEmpty(rigCategory) || string.IsNullOrEmpty(productCategory))
        {
            return false;
        }

        if (string.Equals(rigCategory, productCategory, StringComparison.Ordinal))
        {
            return true;
        }

        return BroadRigCategories.TryGetValue(rigCategory, out var covered) && covered.Contains(productCategory);
    }
}
