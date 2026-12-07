namespace Eve.Application.Commands;

/// <summary>新建制造计划的入参。只含 v1 的 <c>PlanRepository.save()</c> 真正写入的那些列。</summary>
/// <param name="ProductTypeId">产出物类型 ID。</param>
/// <param name="ProductName">产出物名（保存时的快照，便于列表直接显示）。</param>
/// <param name="BlueprintTypeId">蓝图类型 ID；无蓝图时为 null。</param>
/// <param name="Runs">作业轮数，至少 1。</param>
/// <param name="Parallels">并行产线数，至少 1。</param>
/// <param name="MeLevel">材料效率等级。</param>
/// <param name="TeLevel">时间效率等级。</param>
/// <param name="MaterialHub">材料买入枢纽。</param>
/// <param name="SellHub">成品卖出枢纽。</param>
/// <param name="Facility">设施名。</param>
/// <param name="CharacterName">执行人物。</param>
/// <param name="Status">状态；默认 pending。</param>
/// <param name="Profit">单轮利润。</param>
/// <param name="Margin">利润率。</param>
/// <param name="Score">综合分。</param>
/// <param name="MaterialCost">材料成本。</param>
/// <remarks>
/// 与 v1 对齐的要点：<c>materials_ready</c> 在 v1 的 INSERT 里**硬编码为 1**（不是参数），
/// v2 保持同样行为；<c>created_at</c> 由存储层生成，不由调用方传。
/// </remarks>
public sealed record CreatePlanCommand(
    int ProductTypeId,
    string ProductName,
    int? BlueprintTypeId,
    int Runs,
    int Parallels,
    int MeLevel,
    int TeLevel,
    string MaterialHub,
    string SellHub,
    string Facility,
    string CharacterName,
    string Status,
    double Profit,
    double Margin,
    double Score,
    double MaterialCost)
{
    /// <summary>把订单可编辑字段的合法集合（对应 v1 的 ALLOWED_FIELDS 白名单）。</summary>
    /// <remarks>白名单的作用是防止把任意列名拼进 UPDATE 语句（v1 用 f-string 拼列名）。</remarks>
    public static readonly IReadOnlySet<string> UpdatableFields = new HashSet<string>(StringComparer.Ordinal)
    {
        "product_type_id", "product_name", "blueprint_type_id", "runs", "parallels",
        "me_level", "te_level", "mat_hub", "sell_hub", "facility", "char_name",
        "status", "profit", "margin", "score", "material_cost", "created_at",
        "started_at", "completed_at", "facility_cost_mult", "calculated_time",
        "notes", "group_number", "sub_level", "output_location", "market_margin",
        "personal_margin", "daily_output", "materials_ready", "iskph",
        "deposit_hangar_id", "deposited", "assigned_blueprint_id", "mat_hangar_id",
        "material_short", "deducted_materials", "material_cost_snapshot",
        "solar_system_id", "source_mother_ids", "component_parent_type_id", "demand",
        "activity", "decryptor_type_id", "success_rate", "research_target_level",
        "actual_output_runs", "bp_attempt_short", "subitem_cost_snapshot",
    };
}

/// <summary>生产计划写入。</summary>
/// <remarks>所有实现必须只在 user 库上写；ref / mkt / bp 三库是只读派生数据。</remarks>
public interface IPlanRepository
{
    /// <summary>新建一条计划。</summary>
    /// <param name="command">新建入参。</param>
    /// <returns>新行的主键 id。</returns>
    /// <remarks>副作用：向 user.production_plans 插入一行。</remarks>
    long Create(CreatePlanCommand command);

    /// <summary>按白名单字段更新一条计划。</summary>
    /// <param name="planId">计划 id。</param>
    /// <param name="fields">要改的列名与值；不在白名单里的键会被拒绝。</param>
    /// <returns>是否有行被改动。</returns>
    /// <exception cref="ArgumentException">出现白名单之外的列名，或值为不支持的 CLR 类型。</exception>
    /// <remarks>副作用：更新 user.production_plans。字段名仍是拼进 SQL 的（SQLite 不支持参数化列名），所以白名单是必需的安全边界。</remarks>
    bool Update(long planId, IReadOnlyDictionary<string, object?> fields);

    /// <summary>删除一条计划。</summary>
    /// <param name="planId">计划 id。</param>
    /// <returns>是否真的删掉了。</returns>
    /// <remarks>副作用：删除 user.production_plans 的一行。</remarks>
    bool Delete(long planId);
}
