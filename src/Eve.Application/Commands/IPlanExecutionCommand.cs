namespace Eve.Application.Commands;

/// <summary>材料在本次状态迁移里的实际变动量。</summary>
/// <param name="TypeId">材料 type_id。</param>
/// <param name="Need">本次需要的数量（已按 ME / 尝试次数折算）。</param>
/// <param name="Owned">操作前该机库的存量。</param>
/// <param name="Delta">实际变动量，**一律非负**：<c>Start</c> 是扣减量、<c>Cancel</c> 是返还量。</param>
/// <param name="Missing">按 <see cref="Need"/> 与 <see cref="Owned"/> 算出的缺口（不足为 0）。</param>
/// <remarks>
/// 方向由 <see cref="PlanExecutionResult.Code"/> 决定，而不是靠符号：
/// 用负号表示返还会让「扣了 0 件」与「退了 0 件」在数值上无法区分，
/// 而这两种情况在启动/撤销的日志里必须分得清。
/// </remarks>
public sealed record PlanMaterialMovement(int TypeId, long Need, long Owned, long Delta, long Missing);

/// <summary>一次计划状态迁移的结果。</summary>
/// <param name="Ok">是否成功。</param>
/// <param name="Code">结果码，见各操作文档里的取值表。</param>
/// <param name="Message">给用户看的中文说明。</param>
/// <param name="PlanId">计划 id。</param>
/// <param name="StatusBefore">迁移前的状态（读库权威值）；行不存在时为 null。</param>
/// <param name="StatusAfter">迁移后的状态；失败时为 null（库里的值没动）。</param>
/// <param name="Materials">材料变动明细；无材料操作时为空集合。</param>
/// <param name="MaterialCost">本次变动的材料成本合计（按机库加权平均成本算）。</param>
public sealed record PlanExecutionResult(
    bool Ok,
    string Code,
    string Message,
    long PlanId,
    string? StatusBefore = null,
    string? StatusAfter = null,
    IReadOnlyList<PlanMaterialMovement>? Materials = null,
    double MaterialCost = 0)
{
    /// <summary>成功结果。</summary>
    /// <param name="code">结果码。</param>
    /// <param name="message">说明。</param>
    /// <param name="planId">计划 id。</param>
    /// <param name="before">迁移前状态。</param>
    /// <param name="after">迁移后状态。</param>
    /// <param name="materials">材料明细。</param>
    /// <param name="materialCost">材料成本合计。</param>
    /// <returns>成功结果。</returns>
    public static PlanExecutionResult Success(
        string code,
        string message,
        long planId,
        string? before,
        string? after,
        IReadOnlyList<PlanMaterialMovement>? materials = null,
        double materialCost = 0)
        => new(true, code, message, planId, before, after, materials ?? [], materialCost);

    /// <summary>失败结果。</summary>
    /// <param name="code">结果码。</param>
    /// <param name="message">说明。</param>
    /// <param name="planId">计划 id。</param>
    /// <param name="before">当前状态（若能读到）。</param>
    /// <returns>失败结果；<c>StatusAfter</c> 恒为 null —— 失败时库里的状态没有变。</returns>
    public static PlanExecutionResult Fail(string code, string message, long planId, string? before = null)
        => new(false, code, message, planId, before, null, [], 0);
}

/// <summary>计划执行的三个核心状态迁移（v1 <c>services/plan_execution.py</c> 的写操作子集）。</summary>
/// <remarks>
/// <para>
/// 只移植 **Start / Complete / Cancel** —— v1 那 25 个函数里其余的都是读路径、蓝图绑定
/// 或部分启动拆行，各自依赖尚未移植的评分链路。三个状态迁移是计划能「跑起来」的最小闭环：
/// pending → running →（ready / 撤销回 pending）。
/// </para>
/// <para>
/// **v1 的两列快照是这里的关键，不是冗余**：<c>started_at/status</c> 只是人看得见的那一面，
/// 真正决定「撤销时能不能把材料还回去」的是 <c>deducted_materials</c>（扣了哪些、各多少）
/// 与 <c>material_cost_snapshot</c>（按当时的单价）。只改 status 而不写快照，
/// 用户的材料会永久消失 —— 这是本接口存在的核心理由。
/// </para>
/// <para>
/// 实现必须在**一个显式事务**里完成「状态 + 库存」两件事：状态改了但料没扣（或反过来）
/// 都是破坏材料守恒的中间态。
/// </para>
/// </remarks>
public interface IPlanExecutionCommand
{
    /// <summary>启动计划：校验材料 → 扣减库存 → 写 started_at / status='running' 与两列快照。</summary>
    /// <param name="planId">计划 id。</param>
    /// <param name="matHangarId">
    /// 生效材料机库；null 用计划行上已存的 <c>mat_hangar_id</c>。
    /// 传值时会一并写回该列，保证撤销时按同一机库返还。
    /// </param>
    /// <param name="allowShort">
    /// 材料不足时是否强制启动。true 时按实际库存**扣到 0**（不扣成负数），
    /// 并把缺口写进 <c>material_short</c> 以便界面提示补料 —— 这是 v1 的口径。
    /// </param>
    /// <returns>
    /// 结果。code 取值：<c>ok</c> / <c>no_id</c> / <c>not_found</c> / <c>already_started</c> /
    /// <c>already_ready</c> / <c>already_completed</c> /
    /// <c>material_hangar_missing</c> / <c>material_short</c> / <c>requirement_failed</c> /
    /// <c>snapshot_exists</c> / <c>concurrent</c> / <c>write_failed</c>。
    /// </returns>
    /// <remarks>副作用：写 user.production_plans 与 user.inventory_items。</remarks>
    PlanExecutionResult Start(long planId, int? matHangarId = null, bool allowShort = false);

    /// <summary>完成计划：running/ready → <c>ready</c>（已造完、待下线）。</summary>
    /// <param name="planId">计划 id。</param>
    /// <returns>
    /// 结果。code 取值：<c>ok</c> / <c>already_ready</c> / <c>not_started</c> / <c>not_found</c> /
    /// <c>write_failed</c>。
    /// </returns>
    /// <remarks>
    /// <para>
    /// **只做状态迁移，不入库成品、不消耗蓝图流程**：v1 的「下线」把这两件事和置 completed
    /// 绑在一起，而它们依赖尚未移植的产出量与 BPC 消耗口径。置 ready 是「线跑完了」这个
    /// 事实本身，入库留给后续的下线操作，否则半套实现会在用户库里记错成本价。
    /// </para>
    /// <para>副作用：写 user.production_plans。已扣材料与启动快照**保持不动**（下线要用）。</para>
    /// </remarks>
    /// <summary>Bind a blueprint copy to a plan, reserving some of its runs.</summary>
    /// <param name="planId">Plan id.</param>
    /// <param name="blueprintId">Row id in <c>user.user_blueprints</c>.</param>
    /// <param name="runsUsed">How many of that copy's runs this binding reserves.</param>
    /// <returns>The outcome.</returns>
    /// <remarks>
    /// <para>
    /// The binding table's quota column is <c>runs_used</c>, not <c>runs_reserved</c> as the
    /// migration notes say -- the column was checked against the real database.
    /// </para>
    /// <para>
    /// A plan may hold several bindings: a line can be fed by more than one copy of the
    /// blueprint. Reserving is bookkeeping; the runs are only deducted when the plan is
    /// delivered, so a cancelled plan costs the user nothing.
    /// </para>
    /// <para>Side effect: writes user.plan_blueprint_bindings.</para>
    /// </remarks>
    PlanExecutionResult BindBlueprint(long planId, long blueprintId, int runsUsed);
    PlanExecutionResult Complete(long planId);

    /// <summary>下线入库：ready → completed，并把成品写进产出机库。</summary>
    /// <param name="planId">Plan id.</param>
    /// <param name="productHangarId">Hangar receiving the goods; null falls back to the default from settings.</param>
    /// <returns>The outcome.</returns>
    /// <remarks>
    /// <para>
    /// This is the step that turns "the plan says it is built" into "the goods are in the hangar".
    /// Until it runs the materials are consumed and nothing has appeared: the user has paid
    /// and owns nothing, which is the one state the inventory must never be left in.
    /// </para>
    /// <para>
    /// Unit cost is <c>total cost / output quantity</c>, with total cost taken from the start
    /// snapshot. The stored cost then drives the inventory page's profit numbers, so getting
    /// it wrong here quietly corrupts every later calculation.
    /// </para>
    /// <para>Side effect: writes user.inventory_items and user.production_plans in one transaction.</para>
    /// </remarks>
    PlanExecutionResult Deliver(long planId, int? productHangarId = null);

    /// <summary>撤销启动：running/ready → <c>pending</c>，并把已扣材料按快照还给材料机库。</summary>
    /// <param name="planId">计划 id。</param>
    /// <returns>
    /// 结果。code 取值：<c>ok</c> / <c>not_started</c> / <c>not_found</c> / <c>concurrent</c> /
    /// <c>write_failed</c>。<see cref="PlanExecutionResult.Materials"/> 里是**返还**清单。
    /// </returns>
    /// <remarks>
    /// <para>
    /// 返还数量取 <c>deducted_materials</c> 快照（精确还原，不依赖重算 —— 重算会因价格、
    /// ME 或配方变更而算出与当初扣减不同的量，用户就会凭空多出或少掉材料）；
    /// 旧行没有快照时回退「需求 − 缺口」推导，与 v1 一致。
    /// </para>
    /// <para>返还单价优先取 <c>material_cost_snapshot</c> 的启动单价，避免把机库加权平均成本稀释。</para>
    /// <para>副作用：写 user.production_plans、user.inventory_items，并清空 user.plan_blueprint_bindings 里本计划的占用。</para>
    /// </remarks>
    PlanExecutionResult Cancel(long planId);

    /// <summary>把已完成的计划设为待生产（复用）。</summary>
    /// <param name="planId">计划 id。</param>
    /// <returns>结果。</returns>
    /// <remarks>
    /// <para>
    /// **只对终态（completed/done）生效**。效果是把行重置回 pending 供再次启动，
    /// **不返还材料也不触碰库存** —— 成品已入库、材料已消耗，复用是同一张计划跑第二轮。
    /// </para>
    /// <para>
    /// **必须清掉这 9 个字段**（v1 reset_plan_for_reuse 的口径）：
    /// status / started_at / completed_at / deposited / material_short /
    /// deducted_materials / material_cost_snapshot / actual_output_runs / bp_attempt_short。
    /// </para>
    /// <para>
    /// 最容易漏的是 actual_output_runs：v1 注释写明「不清它，待下线判定会认为已回填过，
    /// 复用的第二轮不再弹回填窗，产出/成本还会沿用上一轮的旧值」。
    /// bp_attempt_short 同理 —— 不清会被当成「本轮缺口」展示。
    /// 快照类字段也必须清，否则「复用后未重新启动就再次下线」会误用上一轮的启动成本。
    /// </para>
    /// <para>副作用：写 user.production_plans，并清空 user.plan_blueprint_bindings 里本计划的占用。</para>
    /// </remarks>
    PlanExecutionResult ResetForReuse(long planId);
}
