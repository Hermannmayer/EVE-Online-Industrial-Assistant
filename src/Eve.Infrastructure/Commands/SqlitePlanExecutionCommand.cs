using System.Globalization;
using System.Text.Json;
using Eve.Application.Commands;
using Eve.Domain.Formulas;
using Eve.Domain.Plans;
using Eve.Domain.Planning;
using Eve.Domain.Research;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>计划执行写路径（Start / Complete / Cancel）的 SQLite 实现。**只写 user 库**。</summary>
/// <remarks>
/// <para>
/// 移植自 v1 <c>services/plan_execution.py</c> 的三个状态迁移。v1 把「校验 / 扣料 / 绑定蓝图 /
/// 改状态」揉在一个函数里还夹着评分链路；这里只保留三个迁移的骨架，
/// 因为计划能跑起来的最小闭环就是 pending → running →（ready / 撤销回 pending）。
/// </para>
/// <para>
/// **每个操作一个显式事务，任一语句失败整体回滚。** 这不是风格问题：v1 为此写了整段
/// SAVEPOINT 逻辑，因为「状态改成 running 但料没扣」或「料扣了但状态没改」都是破坏材料守恒的
/// 中间态 —— 前者让用户凭空多出材料，后者让材料凭空消失且没有任何快照可还原。
/// </para>
/// <para>
/// **状态迁移一律用条件 UPDATE 抢占，再检查受影响行数**（v1 的做法）。先 SELECT 判断再 UPDATE
/// 会在两个窗口之间留下竞态：并发启动会让同一份材料被扣两次。条件 UPDATE 让 SQLite 自己保证
/// 「只有从合法前置状态出发的那一次能成功」。
/// </para>
/// <para>
/// 蓝图绑定（<c>plan_blueprint_bindings</c>）与成品入库**刻意不做**：它们依赖尚未移植的
/// BPC 流程消耗与产出量口径，而半套实现会在用户库里写错成本价。撤销时只清理本计划的绑定行
/// （释放占用），不修改蓝图库存本身。
/// </para>
/// </remarks>
public sealed class SqlitePlanExecutionCommand : IPlanExecutionCommand
{
    /// <summary>库里时间列的格式（与 v1 的 _TIME_FMT 一致，naive UTC）。</summary>
    private const string TimeFormat = "yyyy-MM-dd HH:mm:ss";

    /// <summary>启动被状态拦下时的错误码与文案。</summary>
    /// <remarks>
    /// **错误码优先级：状态先于材料**（v1 的 03-7）。旧实现先校验材料再判状态，
    /// 于是「已完成」的计划被报成「材料不足」，用户照着提示去补料，补完还是启动不了。
    /// </remarks>
    private static readonly Dictionary<string, (string Code, string Message)> StartStatusRejections =
        new(StringComparer.Ordinal)
        {
            [PlanStatus.InProgress] = ("already_started", "计划已在生产中"),
            [PlanStatus.Running] = ("already_started", "计划已在生产中"),
            [PlanStatus.Ready] = ("already_ready", "计划已到期待下线，不能再次启动（请先完成或撤销启动）"),
            [PlanStatus.Completed] = ("already_completed", "计划已完成，请先重置为生产中"),
            [PlanStatus.Done] = ("already_completed", "计划已完成，请先重置为生产中"),
        };

    /// <summary>无材料机库时的统一拒绝文案（v1 的 03-10 用户决策）。</summary>
    /// <remarks>
    /// 旧行为是「未设机库 → 跳过校验与扣减直接开产」（无料造物），材料守恒被绕过。
    /// 现在与「材料不足」同族拒绝，而不是静默放行。
    /// </remarks>
    private const string MaterialHangarMissing =
        "未设置材料机库，无法扣料启动。请先给计划设置材料机库后重试：材料从该机库扣减，撤销启动时按同一机库返还。";

    /// <summary>写快照 JSON 用的序列化选项：**键名必须小写**。</summary>
    /// <remarks>
    /// v1 的 <c>parse_cost_snapshot</c> 读的是 <c>data.get("total")</c> / <c>data.get("unit")</c>，
    /// 而 System.Text.Json 默认按属性名原样输出 PascalCase（<c>"Total"</c>）。
    /// 不改命名的后果是**静默的**：撤销时解析不到 unit 就回退成机库当前加权成本，
    /// 材料照退、金额却与当初扣减时不一致 —— 没有任何报错，只是账面慢慢歪掉。
    /// </remarks>
    private static readonly JsonSerializerOptions SnapshotJsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    private readonly EveDatabase _database;

    /// <summary>创建计划执行命令。</summary>
    /// <param name="database">连接工厂。</param>
    public SqlitePlanExecutionCommand(EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
    }

    /// <inheritdoc />
    public PlanExecutionResult Start(long planId, int? matHangarId = null, bool allowShort = false)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        try
        {
            // 需求要跨库读配方：user（计划/库存）+ bp（配方）。
            using var scope = _database.Acquire(DatabaseAlias.User, DatabaseAlias.Blueprint);
            using var transaction = scope.Connection.BeginTransaction();

            var row = LoadPlan(scope, transaction, planId);
            if (row is null)
            {
                return PlanExecutionResult.Fail("not_found", "计划不存在", planId);
            }

            var status = Normalize(row.Status);

            // 0. 状态前置检查。条件 UPDATE 仍保留同一白名单作并发防线，这里是给用户看得懂的拒绝理由。
            if (!string.Equals(status, PlanStatus.Pending, StringComparison.Ordinal))
            {
                var (rejectionCode, rejectionMessage) =
                    StartStatusRejections.TryGetValue(status, out var rejection)
                        ? rejection
                        : ("not_found", "计划不存在");
                return PlanExecutionResult.Fail(rejectionCode, rejectionMessage, planId, status);
            }

            // 1. 已残留扣料快照的行不许再启动：再扣一次会覆盖快照，撤销时只退一轮，净丢一轮材料。
            if (!string.IsNullOrWhiteSpace(row.DeductedMaterials))
            {
                return PlanExecutionResult.Fail(
                    "snapshot_exists",
                    "计划残留上次启动的扣料快照，请先撤销启动或重置计划后再试",
                    planId,
                    status);
            }

            // 2. 材料机库闸门：没有机库 = 无处扣料，一律拒绝（v1 的 03-10）。
            var hangar = matHangarId is > 0 ? matHangarId.Value : Math.Max(0, row.MatHangarId);
            if (hangar <= 0)
            {
                return PlanExecutionResult.Fail("material_hangar_missing", MaterialHangarMissing, planId, status);
            }

            // 2.5 绑定的 BPC 流程够不够。绑了但流程不足时**必须拒绝启动** ——
            //     放到下线时才失败，材料已经扣完了，用户退不回去。
            var bpcShortfall = CheckBoundRuns(scope, transaction, planId);
            if (bpcShortfall is not null)
            {
                return PlanExecutionResult.Fail("insufficient_bpc_runs", bpcShortfall, planId, status);
            }
            // 3. 算材料需求。算不出就**拒绝启动**，不能按「零需求」静默放行 ——
            //    那会不校验、不扣料直接开产，材料守恒被无声破坏。
            IReadOnlyList<MaterialRequirement> requirements;
            try
            {
                requirements = ComputeRequirements(scope, transaction, row);
            }
            catch (UnsupportedRequirementException ex)
            {
                return PlanExecutionResult.Fail("requirement_failed", ex.Message, planId, status);
            }

            var stock = LoadStock(scope, transaction, hangar);
            requirements = [.. requirements.Select(need => need with { Owned = OwnedOf(stock, need.TypeId) })];

            var shortfalls = requirements.Where(need => need.Need > need.Owned).ToList();
            if (shortfalls.Count > 0 && !allowShort)
            {
                return PlanExecutionResult.Fail(
                    "material_short",
                    $"材料不足 {shortfalls.Count} 种",
                    planId,
                    status);
            }

            // 4. 抢占状态。白名单只放 pending（黑名单会漏掉 ready → 二次扣料）。
            var now = DateTime.UtcNow.ToString(TimeFormat, CultureInfo.InvariantCulture);
            var solarSystemId = LoadHangarSystemId(scope, transaction, hangar);

            int claimed;
            using (var claim = scope.CreateCommand(
                "UPDATE user.production_plans SET status = $running, started_at = $now, " +
                "mat_hangar_id = COALESCE($hangar, mat_hangar_id), " +
                "solar_system_id = COALESCE($solar, solar_system_id) " +
                "WHERE id = $id AND status = $pending AND COALESCE(deducted_materials, '') = ''"))
            {
                claim.Transaction = transaction;
                claim.Parameters.AddWithValue("$running", PlanStatus.Running);
                claim.Parameters.AddWithValue("$now", now);
                claim.Parameters.AddWithValue("$hangar", hangar);
                claim.Parameters.AddWithValue("$solar", (object?)solarSystemId ?? DBNull.Value);
                claim.Parameters.AddWithValue("$id", planId);
                claim.Parameters.AddWithValue("$pending", PlanStatus.Pending);
                claimed = claim.ExecuteNonQuery();
            }

            if (claimed == 0)
            {
                // 条件没中：要么被并发动了，要么快照在这几行之间冒出来。整体回滚，不留半截状态。
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "concurrent",
                    "计划状态在操作过程中被改变，已回滚，请刷新后重试",
                    planId,
                    status);
            }

            // 5. 扣料。**成本单价必须在扣减之前取**：扣到 0 时行会被删掉，扣完再取只能得到 0。
            var costMap = LoadCostMap(scope, transaction, hangar);
            var deducted = new List<PlanMaterialMovement>(requirements.Count);
            var snapshot = new Dictionary<string, long>(StringComparer.Ordinal);
            var unitSnapshot = new Dictionary<string, double>(StringComparer.Ordinal);
            var costTotal = 0.0;

            foreach (var need in requirements)
            {
                if (need.Need <= 0)
                {
                    continue;
                }

                var taken = DeductItem(scope, transaction, hangar, need.TypeId, need.Need);
                costMap.TryGetValue(need.TypeId, out var unitCost);
                if (taken > 0)
                {
                    snapshot[need.TypeId.ToString(CultureInfo.InvariantCulture)] = taken;
                    unitSnapshot[need.TypeId.ToString(CultureInfo.InvariantCulture)] = Math.Round(unitCost, 4);
                    costTotal += unitCost * taken;
                }

                deducted.Add(new PlanMaterialMovement(
                    need.TypeId,
                    need.Need,
                    need.Owned,
                    taken,
                    Math.Max(0, need.Need - need.Owned)));
            }

            // 6. 写两列快照。没有它们就没有「撤销时把材料还回去」的依据 —— 这不是冗余字段。
            var shortJson = shortfalls.Count == 0
                ? string.Empty
                : JsonSerializer.Serialize(shortfalls.ToDictionary(
                    need => need.TypeId.ToString(CultureInfo.InvariantCulture),
                    need => need.Need - need.Owned));

            var costJson = JsonSerializer.Serialize(
                new MaterialCostSnapshot(Math.Round(costTotal, 2), unitSnapshot),
                SnapshotJsonOptions);

            using (var persist = scope.CreateCommand(
                "UPDATE user.production_plans SET deducted_materials = $deducted, " +
                "material_cost_snapshot = $cost, material_short = $short WHERE id = $id"))
            {
                persist.Transaction = transaction;
                persist.Parameters.AddWithValue("$deducted", JsonSerializer.Serialize(snapshot));
                persist.Parameters.AddWithValue("$cost", costJson);
                persist.Parameters.AddWithValue("$short", shortJson);
                persist.Parameters.AddWithValue("$id", planId);
                persist.ExecuteNonQuery();
            }

            transaction.Commit();

            var message = shortfalls.Count == 0
                ? "计划已启动"
                : $"计划已启动，材料缺口 {shortfalls.Count} 种已标记待补";

            return PlanExecutionResult.Success(
                "ok", message, planId, status, PlanStatus.Running, deducted, Math.Round(costTotal, 2));
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "启动失败（数据库错误）：" + ex.Message, planId);
        }
    }

    /// <inheritdoc />
    public PlanExecutionResult Complete(long planId)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            var row = LoadPlan(scope, transaction, planId);
            if (row is null)
            {
                return PlanExecutionResult.Fail("not_found", "计划不存在", planId);
            }

            var status = Normalize(row.Status);

            if (string.Equals(status, PlanStatus.Ready, StringComparison.Ordinal))
            {
                // 幂等：倒计时到期后 expire 也会把它置成 ready，用户再点一次完成不该报错。
                transaction.Rollback();
                return PlanExecutionResult.Success(
                    "already_ready", "计划已到期待下线", planId, status, status);
            }

            // pending 没有扣过料：不允许直接「完成」，否则凭空冒出一个已完工的计划而材料从未出库。
            if (!PlanStatus.LockedStatuses.Contains(status, StringComparer.Ordinal))
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "not_started",
                    "计划尚未启动（材料未扣减），请先启动再完成",
                    planId,
                    status);
            }

            // 条件 UPDATE 抢占：只有从已锁料状态出发的那一次能成功，并发完成不会双写。
            var now = DateTime.UtcNow.ToString(TimeFormat, CultureInfo.InvariantCulture);
            int affected;
            using (var command = scope.CreateCommand(
                "UPDATE user.production_plans SET status = $ready, completed_at = $now " +
                "WHERE id = $id AND status IN ($s1, $s2)"))
            {
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$ready", PlanStatus.Ready);
                command.Parameters.AddWithValue("$now", now);
                command.Parameters.AddWithValue("$id", planId);
                command.Parameters.AddWithValue("$s1", PlanStatus.InProgress);
                command.Parameters.AddWithValue("$s2", PlanStatus.Running);
                affected = command.ExecuteNonQuery();
            }

            if (affected == 0)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "concurrent",
                    "计划状态在操作过程中被改变，已回滚，请刷新后重试",
                    planId,
                    status);
            }

            transaction.Commit();

            // 已扣材料与启动快照**保持不动**：下线入库时要用它们算成本价。
            return PlanExecutionResult.Success("ok", "计划已完成，待下线入库", planId, status, PlanStatus.Ready);
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "完成失败（数据库错误）：" + ex.Message, planId);
        }
    }

    /// <inheritdoc />
    public PlanExecutionResult Deliver(long planId, int? productHangarId = null)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            var row = LoadPlan(scope, transaction, planId);
            if (row is null)
            {
                return PlanExecutionResult.Fail("not_found", "计划不存在", planId);
            }

            var status = Normalize(row.Status);
            if (!string.Equals(status, PlanStatus.Ready, StringComparison.Ordinal))
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "not_ready",
                    "计划还没造完（需先完成到待下线状态）",
                    planId,
                    status);
            }

            var hangar = productHangarId is > 0
                ? productHangarId.Value
                : ReadDepositHangar(scope, transaction, planId);

            if (hangar <= 0)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "no_product_hangar",
                    "未设置产出机库，无法入库。请先给计划设置产出机库后重试。",
                    planId,
                    status);
            }

            var perRun = ReadProductPerRun(row.ProductTypeId);
            if (perRun <= 0)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "no_product_recipe",
                    "读不到该产物的每轮产出数量，无法入库",
                    planId,
                    status);
            }

            // 总倍数 = runs × parallels（PlanMetrics.TotalMultiplier 的同一口径）。
            // 产出量按它计算，不能只乘 runs —— 并行线各造一份。
            var runs = Math.Max(row.Runs, 1);
            var parallels = Math.Max(row.Parallels, 1);
            var outputQty = (long)runs * parallels * perRun;

            // 单件成本 = 材料快照总额 / 产出量。
            // 快照为空说明启动时没有扣料记录，此时入库成本记 0 而不是瞎猜市价 ——
            // 猜出来的成本会让库存页的利润全是假的。
            var totalCost = ParseSnapshotTotal(row.MaterialCostSnapshot);
            var unitCost = outputQty > 0 ? totalCost / outputQty : 0;

            UpsertInventory(scope, transaction, hangar, row.ProductTypeId, outputQty, unitCost);

            // 条件 UPDATE 抢占，与 Complete 同一套写法。
            var now = DateTime.UtcNow.ToString(TimeFormat, CultureInfo.InvariantCulture);
            int affected;
            using (var command = scope.CreateCommand(
                "UPDATE user.production_plans SET status = $done, deposited = 1, completed_at = COALESCE(completed_at, $now) " +
                "WHERE id = $id AND status = $ready"))
            {
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$done", PlanStatus.Completed);
                command.Parameters.AddWithValue("$now", now);
                command.Parameters.AddWithValue("$id", planId);
                command.Parameters.AddWithValue("$ready", PlanStatus.Ready);
                affected = command.ExecuteNonQuery();
            }

            if (affected == 0)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "concurrent",
                    "计划状态在操作过程中被改变，已回滚，请刷新后重试",
                    planId,
                    status);
            }

            // 扣减绑定占用的 BPC 流程。放在释放绑定之前 ——
            // 顺序反了就没有 runs_used 可读了，流程永远扣不掉。
            ConsumeBoundRuns(scope, transaction, planId);

            // 蓝图绑定在成品入库后释放：先放绑定再入库，中途失败会让 BPC 白丢。
            using (var release = scope.CreateCommand(
                "DELETE FROM user.plan_blueprint_bindings WHERE plan_id = $id"))
            {
                release.Transaction = transaction;
                release.Parameters.AddWithValue("$id", planId);
                release.ExecuteNonQuery();
            }

            transaction.Commit();

            var message = string.Create(
                CultureInfo.InvariantCulture,
                $"已下线入库：{outputQty} 件进机库 {hangar}，单件成本 {unitCost:N2}");
            return PlanExecutionResult.Success("ok", message, planId, status, PlanStatus.Completed);
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "下线失败（数据库错误）：" + ex.Message, planId);
        }
    }


    /// <summary>Check that every bound BPC still has the runs this plan reserves.</summary>
    /// <param name="scope">Connection.</param>
    /// <param name="transaction">Transaction.</param>
    /// <param name="planId">Plan id.</param>
    /// <returns>Null when fine, otherwise a message naming the short copy.</returns>
    /// <remarks>
    /// Blueprint originals (<c>is_bpo = 1</c>) have no run limit, so they are skipped.
    /// A BPC with fewer runs than the plan needs would be consumed past zero, which the
    /// database would happily do -- <c>runs</c> is just a number.
    /// </remarks>
    private static string? CheckBoundRuns(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        long planId)
    {
        using var command = scope.CreateCommand(
            "SELECT b.blueprint_id, b.runs_used, u.runs, u.is_bpo " +
            "FROM user.plan_blueprint_bindings b " +
            "JOIN user.user_blueprints u ON u.id = b.blueprint_id " +
            "WHERE b.plan_id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            if (!reader.IsDBNull(3) && reader.GetInt64(3) != 0)
            {
                continue;
            }

            var blueprintId = reader.GetInt64(0);
            var needed = reader.GetInt32(1);
            var available = reader.IsDBNull(2) ? 0 : reader.GetInt32(2);

            if (available < needed)
            {
                return string.Create(
                    CultureInfo.InvariantCulture,
                    $"绑定的蓝图副本 #{blueprintId} 只剩 {available} 个流程，本计划需要 {needed} 个。");
            }
        }

        return null;
    }

    /// <summary>Deduct the runs each binding reserved.</summary>
    /// <param name="scope">Connection.</param>
    /// <param name="transaction">Transaction.</param>
    /// <param name="planId">Plan id.</param>
    /// <remarks>
    /// The guarded UPDATE (<c>AND runs &gt;= $n</c>) means a concurrent delivery cannot
    /// drive the count negative: whichever statement arrives second simply affects no rows.
    /// </remarks>
    private static void ConsumeBoundRuns(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        long planId)
    {
        var bindings = new List<(long BlueprintId, int RunsUsed)>();
        using (var read = scope.CreateCommand(
            "SELECT blueprint_id, runs_used FROM user.plan_blueprint_bindings WHERE plan_id = $id"))
        {
            read.Transaction = transaction;
            read.Parameters.AddWithValue("$id", planId);

            using var reader = read.ExecuteReader();
            while (reader.Read())
            {
                bindings.Add((reader.GetInt64(0), reader.GetInt32(1)));
            }
        }

        foreach (var (blueprintId, runsUsed) in bindings)
        {
            using var update = scope.CreateCommand(
                "UPDATE user.user_blueprints SET runs = runs - $n " +
                "WHERE id = $id AND is_bpo = 0 AND runs >= $n");
            update.Transaction = transaction;
            update.Parameters.AddWithValue("$n", runsUsed);
            update.Parameters.AddWithValue("$id", blueprintId);
            update.ExecuteNonQuery();
        }
    }

    /// <inheritdoc />
    public PlanExecutionResult BindBlueprint(long planId, long blueprintId, int runsUsed)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        if (blueprintId <= 0)
        {
            return PlanExecutionResult.Fail("no_blueprint", "蓝图 id 无效", planId);
        }

        if (runsUsed <= 0)
        {
            return PlanExecutionResult.Fail("bad_runs", "占用的流程数必须大于 0", planId);
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User);
            using var transaction = scope.Connection.BeginTransaction();

            // 先确认蓝图存在且流程够：绑定一条不存在的蓝图会让下线时静默扣不掉。
            using (var check = scope.CreateCommand(
                "SELECT is_bpo, runs FROM user.user_blueprints WHERE id = $id"))
            {
                check.Transaction = transaction;
                check.Parameters.AddWithValue("$id", blueprintId);

                using var reader = check.ExecuteReader();
                if (!reader.Read())
                {
                    transaction.Rollback();
                    return PlanExecutionResult.Fail("not_found", $"蓝图 {blueprintId} 不存在", planId);
                }

                var isBpo = !reader.IsDBNull(0) && reader.GetInt64(0) != 0;
                var runs = reader.IsDBNull(1) ? 0 : reader.GetInt32(1);
                if (!isBpo && runs < runsUsed)
                {
                    transaction.Rollback();
                    return PlanExecutionResult.Fail(
                        "insufficient_bpc_runs",
                        $"该蓝图副本只剩 {runs} 个流程，无法占用 {runsUsed} 个",
                        planId);
                }
            }

            using (var upsert = scope.CreateCommand(
                "INSERT INTO user.plan_blueprint_bindings (plan_id, blueprint_id, runs_used) " +
                "VALUES ($plan, $bp, $runs) " +
                "ON CONFLICT(plan_id, blueprint_id) DO UPDATE SET runs_used = excluded.runs_used"))
            {
                upsert.Transaction = transaction;
                upsert.Parameters.AddWithValue("$plan", planId);
                upsert.Parameters.AddWithValue("$bp", blueprintId);
                upsert.Parameters.AddWithValue("$runs", runsUsed);
                upsert.ExecuteNonQuery();
            }

            transaction.Commit();
            return PlanExecutionResult.Success(
                "ok",
                string.Create(CultureInfo.InvariantCulture, $"已绑定蓝图副本 #{blueprintId}，占用 {runsUsed} 个流程"),
                planId,
                before: null,
                after: null);
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "绑定失败（数据库错误）：" + ex.Message, planId);
        }
    }
    /// <summary>计划的产出机库。</summary>
    private static int ReadDepositHangar(EveConnectionScope scope, SqliteTransaction transaction, long planId)
    {
        using var command = scope.CreateCommand(
            "SELECT COALESCE(deposit_hangar_id, 0) FROM user.production_plans WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        var value = command.ExecuteScalar();
        return value is null or DBNull ? 0 : Convert.ToInt32(value, CultureInfo.InvariantCulture);
    }

    /// <summary>产物每轮的产出数量。</summary>
    /// <remarks>读不到时返回 0，由调用方拒绝下线而不是按 1 猜测。</remarks>
    private int ReadProductPerRun(int productTypeId)
    {
        if (productTypeId <= 0)
        {
            return 0;
        }

        // 独立只读作用域：写事务只打开了 user 库，bp 没有 ATTACH 进去。
        // 读取的是只读库，与外层 user 事务互不干扰。
        using var bpScope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var command = bpScope.CreateCommand(
            "SELECT COALESCE(quantity, 0) FROM blueprint_products " +
            "WHERE product_type_id = $type AND activity = 'manufacturing' LIMIT 1");
        command.Parameters.AddWithValue("$type", productTypeId);

        var value = command.ExecuteScalar();
        return value is null or DBNull ? 0 : Convert.ToInt32(value, CultureInfo.InvariantCulture);
    }

    /// <summary>成本快照里的材料总额。</summary>
    /// <param name="raw">Snapshot JSON.</param>
    /// <returns>Total, or 0 when the snapshot is missing or unreadable.</returns>
    private static double ParseSnapshotTotal(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw))
        {
            return 0;
        }

        try
        {
            using var document = JsonDocument.Parse(raw);
            return document.RootElement.TryGetProperty("total", out var total)
                && total.TryGetDouble(out var value)
                ? value
                : 0;
        }
        catch (JsonException)
        {
            return 0;
        }
    }

    /// <summary>按加权平均把成品写进库存。</summary>
    /// <remarks>
    /// 加权平均而不是覆盖：同一机库里可能已有同款存货，覆盖会把它们的成本抹成新值，
    /// 库存页的利润随之全错。v1 的 <c>add_to_inventory</c> 用的是同一口径。
    /// </remarks>
    private static void UpsertInventory(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int hangarId,
        int typeId,
        long quantity,
        double unitCost)
    {
        if (quantity <= 0)
        {
            return;
        }

        long existingQty = 0;
        double existingCost = 0;
        long existingId = 0;

        using (var select = scope.CreateCommand(
            "SELECT id, quantity, COALESCE(cost_price, 0) FROM user.inventory_items " +
            "WHERE hangar_id = $hangar AND type_id = $type LIMIT 1"))
        {
            select.Transaction = transaction;
            select.Parameters.AddWithValue("$hangar", hangarId);
            select.Parameters.AddWithValue("$type", typeId);

            using var reader = select.ExecuteReader();
            if (reader.Read())
            {
                existingId = reader.GetInt64(0);
                existingQty = reader.GetInt64(1);
                existingCost = reader.GetDouble(2);
            }
        }

        var newQty = existingQty + quantity;
        var newCost = newQty > 0
            ? ((existingQty * existingCost) + (quantity * unitCost)) / newQty
            : unitCost;

        using var upsert = existingId > 0
            ? scope.CreateCommand(
                "UPDATE user.inventory_items SET quantity = $qty, cost_price = $cost WHERE id = $id")
            : scope.CreateCommand(
                "INSERT INTO user.inventory_items (hangar_id, type_id, quantity, cost_price) " +
                "VALUES ($hangar, $type, $qty, $cost)");
        upsert.Transaction = transaction;
        upsert.Parameters.AddWithValue("$qty", newQty);
        upsert.Parameters.AddWithValue("$cost", Math.Round(newCost, 2));
        if (existingId > 0)
        {
            upsert.Parameters.AddWithValue("$id", existingId);
        }
        else
        {
            upsert.Parameters.AddWithValue("$hangar", hangarId);
            upsert.Parameters.AddWithValue("$type", typeId);
        }

        upsert.ExecuteNonQuery();
    }

    /// <inheritdoc />
    public PlanExecutionResult Cancel(long planId)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User, DatabaseAlias.Blueprint);
            using var transaction = scope.Connection.BeginTransaction();

            var row = LoadPlan(scope, transaction, planId);
            if (row is null)
            {
                return PlanExecutionResult.Fail("not_found", "计划不存在", planId);
            }

            var status = Normalize(row.Status);

            if (!PlanStatus.LockedStatuses.Contains(status, StringComparer.Ordinal))
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "not_started",
                    "仅已启动（生产中 / 待下线）的计划可撤销",
                    planId,
                    status);
            }

            var hangar = Math.Max(0, row.MatHangarId);

            // 返还清单：优先用启动时持久化的快照（精确还原，不依赖评分重算 ——
            // 重算会因价格、ME 或配方变更而算出与当初扣减不同的量，用户就会凭空多出或少掉材料）；
            // 旧行没有快照时回退「需求 − 缺口」推导（v1 的兼容口径）。
            var snapshot = ParseDeductedSnapshot(row.DeductedMaterials);
            var returns = new List<PlanMaterialMovement>();

            if (hangar > 0)
            {
                if (snapshot.Count > 0)
                {
                    foreach (var (typeId, quantity) in snapshot)
                    {
                        if (quantity > 0)
                        {
                            returns.Add(new PlanMaterialMovement(typeId, quantity, quantity, quantity, 0));
                        }
                    }
                }
                else
                {
                    returns.AddRange(DeriveReturns(scope, transaction, row));
                }
            }

            // 返还单价优先取启动快照（与扣减时同一口径）；无快照回退机库当前加权成本。
            var unitCosts = ParseCostSnapshot(row.MaterialCostSnapshot);
            if (unitCosts.Count == 0 && hangar > 0)
            {
                unitCosts = LoadCostMap(scope, transaction, hangar);
            }

            // 先抢占状态再返还：条件 UPDATE 让并发的两次撤销只有一次能成功，
            // 否则「重复撤销重复返还」会让库存翻倍。
            int claimed;
            using (var claim = scope.CreateCommand(
                "UPDATE user.production_plans SET status = $pending, started_at = NULL, " +
                "deducted_materials = '', material_cost_snapshot = '', material_short = '' " +
                "WHERE id = $id AND status IN ($s1, $s2, $s3)"))
            {
                claim.Transaction = transaction;

                // **撤销写回 pending，与 v1 一致**（plan_execution.py 的撤销语句用 status='pending'）。
                // 不引入 v1 没有的 cancelled 状态：v1 的状态机里没有它，
                // 写进去会让 v1 读到「既非 active 也非 terminal」的未知值，行为不可预测。
                // 「已撤销」的痕迹落在「两列快照被清空 + started_at 归 NULL」上。
                claim.Parameters.AddWithValue("$pending", PlanStatus.Pending);
                claim.Parameters.AddWithValue("$id", planId);
                claim.Parameters.AddWithValue("$s1", PlanStatus.InProgress);
                claim.Parameters.AddWithValue("$s2", PlanStatus.Running);
                // ready 一并放行：「已到期待下线」同样占着材料，撤销是它唯一的退料途径。
                claim.Parameters.AddWithValue("$s3", PlanStatus.Ready);
                claimed = claim.ExecuteNonQuery();
            }

            if (claimed == 0)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "concurrent",
                    "计划状态在操作过程中被改变，已回滚，请刷新后重试",
                    planId,
                    status);
            }

            var costTotal = 0.0;
            foreach (var line in returns)
            {
                unitCosts.TryGetValue(line.TypeId, out var unitCost);
                AddItem(scope, transaction, hangar, line.TypeId, line.Delta, unitCost);
                costTotal += unitCost * line.Delta;
            }

            // 释放蓝图占用：清本计划的绑定行。改的是关联表，不碰 user_blueprints 的库存量 ——
            // 撤销只代表「这条线不跑了」，BPC 的流程数没有因此被消耗。
            using (var release = scope.CreateCommand(
                "DELETE FROM user.plan_blueprint_bindings WHERE plan_id = $id"))
            {
                release.Transaction = transaction;
                release.Parameters.AddWithValue("$id", planId);
                release.ExecuteNonQuery();
            }

            transaction.Commit();

            var total = returns.Sum(line => line.Delta);
            var message = total > 0 ? $"已撤销启动，返还 {total} 件材料" : "已撤销启动";
            if (hangar <= 0)
            {
                message += "（未设置材料机库，无材料返还）";
            }

            return PlanExecutionResult.Success(
                "ok", message, planId, status, PlanStatus.Pending, returns, Math.Round(costTotal, 2));
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "撤销失败（数据库错误）：" + ex.Message, planId);
        }
    }

    // ── 读 ────────────────────────────────────────────────

    /// <summary>读一行计划里与执行有关的列。</summary>
    /// <remarks>以 DB 权威值为准：调用方传入的 plan 可能是启动前的旧值。</remarks>
    private static PlanRow? LoadPlan(EveConnectionScope scope, SqliteTransaction transaction, long planId)
    {
        using var command = scope.CreateCommand(
            "SELECT status, activity, product_type_id, runs, parallels, me_level, " +
            "mat_hangar_id, deducted_materials, material_cost_snapshot, material_short, decryptor_type_id " +
            "FROM user.production_plans WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
        {
            return null;
        }

        return new PlanRow(
            reader.IsDBNull(0) ? null : reader.GetString(0),
            reader.IsDBNull(1) ? null : reader.GetString(1),
            reader.IsDBNull(2) ? 0 : reader.GetInt32(2),
            reader.IsDBNull(3) ? 1 : reader.GetInt32(3),
            reader.IsDBNull(4) ? 1 : reader.GetInt32(4),
            reader.IsDBNull(5) ? 0 : reader.GetInt32(5),
            reader.IsDBNull(6) ? 0 : reader.GetInt32(6),
            reader.IsDBNull(7) ? null : reader.GetString(7),
            reader.IsDBNull(8) ? null : reader.GetString(8),
            reader.IsDBNull(9) ? null : reader.GetString(9),
            reader.IsDBNull(10) ? null : reader.GetInt32(10));
    }

    /// <summary>某机库的库存快照（quantity &gt; 0 才计入）。</summary>
    private static Dictionary<int, long> LoadStock(EveConnectionScope scope, SqliteTransaction transaction, int hangarId)
    {
        var stock = new Dictionary<int, long>();
        using var command = scope.CreateCommand(
            "SELECT type_id, quantity FROM user.inventory_items " +
            "WHERE hangar_id = $hangar AND quantity > 0");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$hangar", hangarId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            stock[reader.GetInt32(0)] = reader.GetInt64(1);
        }

        return stock;
    }

    /// <summary>某机库的单位成本快照 {type_id: 加权平均成本}。</summary>
    private static Dictionary<int, double> LoadCostMap(EveConnectionScope scope, SqliteTransaction transaction, int hangarId)
    {
        var map = new Dictionary<int, double>();
        using var command = scope.CreateCommand(
            "SELECT type_id, cost_price FROM user.inventory_items WHERE hangar_id = $hangar");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$hangar", hangarId);

        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            map[reader.GetInt32(0)] = reader.IsDBNull(1) ? 0 : reader.GetDouble(1);
        }

        return map;
    }

    /// <summary>机库所在星系 id；查不到返回 null（写库时保留原值）。</summary>
    private static int? LoadHangarSystemId(EveConnectionScope scope, SqliteTransaction transaction, int hangarId)
    {
        using var command = scope.CreateCommand("SELECT solar_system_id FROM user.hangars WHERE id = $id");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$id", hangarId);
        var value = command.ExecuteScalar();
        return value is null or DBNull ? null : Convert.ToInt32(value, CultureInfo.InvariantCulture);
    }

    /// <summary>读库存里某物品的存量。</summary>
    private static long OwnedOf(Dictionary<int, long> stock, int typeId)
        => stock.TryGetValue(typeId, out var owned) ? owned : 0;

    // ── 材料需求 ────────────────────────────────────────────

    /// <summary>算一条计划的材料需求。</summary>
    /// <remarks>
    /// <para>口径按活动分派，与 v1 <c>material_requirements</c> 一致：</para>
    /// <list type="bullet">
    /// <item><description>
    /// <b>制造 / 反应</b>：取配方一层，按 <c>ceil(基础量 × 总作业数 × (100−ME)/100)</c> **整批取一次整**。
    /// 不是「逐线取整再乘并行」—— 后者会系统性多要货：实测计划 464 的材料 11399，
    /// v1 落库的扣料快照是 2131，逐线口径会算出 2132。这也是「材料够了却报不足」的根因。
    /// </description></item>
    /// <item><description>
    /// <b>发明</b>：T1 蓝图（按产物反查）的 invention 配方 × 总尝试次数（runs × parallels），
    /// 再加每次尝试 1 个解码器。发明不吃 ME，所以 ME 传 0。
    /// </description></item>
    /// <item><description>
    /// <b>拷贝</b>：材料只随**份数**（parallels）放大，不受每份授权流程数影响（官方口径）。
    /// </description></item>
    /// </list>
    /// <para>
    /// 制造 / 反应 / 发明 / 拷贝四种都有一层配方与一条产出记录可查，是**可完整校验**的。
    /// ME/TE 研究类需要额外的等级与物料口径，本次不猜：直接判「算不出需求」并拒绝启动，
    /// 而不是按零需求放行 —— 后者会不校验、不扣料直接开产，材料守恒被无声破坏。
    /// </para>
    /// <para>纯读取，不写库；查不到配方时按「该活动没有材料需求」返回。</para>
    /// </remarks>
    private static IReadOnlyList<MaterialRequirement> ComputeRequirements(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        PlanRow plan)
    {
        var activity = PlanAggregation.NormalizeActivity(plan.Activity);
        var runs = Math.Max(1, plan.Runs);
        var parallels = Math.Max(1, plan.Parallels);
        var meLevel = Math.Clamp(plan.MeLevel, 0, 10);

        if (string.Equals(activity, PlanAggregation.ActivityManufacturing, StringComparison.Ordinal) ||
            string.Equals(activity, PlanAggregation.ActivityReaction, StringComparison.Ordinal))
        {
            var recipe = LoadRecipeByProduct(scope, transaction, plan.ProductTypeId, activity);
            return ToBatchRequirements(recipe, (long)runs * parallels, meLevel);
        }

        if (string.Equals(activity, ResearchFormulas.ActivityInvention, StringComparison.Ordinal))
        {
            // 发明跑在 **T1 输入蓝图**上：产物是 T2 蓝图，T1 由 blueprint_products 反查。
            var inputBlueprint = LoadInventionSourceBlueprint(scope, transaction, plan.ProductTypeId);
            if (inputBlueprint is null)
            {
                return [];
            }

            var recipe = LoadRecipe(scope, transaction, inputBlueprint.Value, activity);
            var attempts = (long)runs * parallels;
            var requirements = ToBatchRequirements(recipe, attempts, 0).ToList();

            // 解码器：每次尝试 1 个，成败都扣（v1 的 job_batch_materials 同口径）。
            if (plan.DecryptorTypeId is > 0)
            {
                requirements.Add(new MaterialRequirement(plan.DecryptorTypeId.Value, attempts, 0));
            }

            return requirements;
        }

        if (string.Equals(activity, ResearchFormulas.ActivityCopying, StringComparison.Ordinal))
        {
            // 拷贝材料只随**份数**放大：每份一份材料清单。
            var recipe = LoadRecipeByProduct(scope, transaction, plan.ProductTypeId, activity);
            return ToBatchRequirements(recipe, parallels, 0);
        }

        // ME/TE 研究：需要「目标等级 − 当前等级」与物料映射，本次不猜口径。
        throw new UnsupportedRequirementException(
            "该计划是 ME/TE 研究作业，材料需求口径尚未移植，已阻止启动（避免不扣料直接开产）。");
    }

    /// <summary>按产物反查配方。</summary>
    private static IReadOnlyList<RecipeLine> LoadRecipeByProduct(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int productTypeId,
        string activity)
    {
        if (productTypeId <= 0)
        {
            return [];
        }

        using var command = scope.CreateCommand(
            "SELECT m.material_type_id, m.quantity FROM bp.blueprint_products p " +
            "JOIN bp.blueprint_materials m " +
            "  ON m.blueprint_type_id = p.blueprint_type_id AND m.activity = p.activity " +
            "WHERE p.product_type_id = $product AND p.activity = $activity");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$product", productTypeId);
        command.Parameters.AddWithValue("$activity", activity);
        return ReadRecipe(command);
    }

    /// <summary>按蓝图类型直接取配方。</summary>
    private static IReadOnlyList<RecipeLine> LoadRecipe(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int blueprintTypeId,
        string activity)
    {
        using var command = scope.CreateCommand(
            "SELECT material_type_id, quantity FROM bp.blueprint_materials " +
            "WHERE blueprint_type_id = $bp AND activity = $activity");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$bp", blueprintTypeId);
        command.Parameters.AddWithValue("$activity", activity);
        return ReadRecipe(command);
    }

    private static IReadOnlyList<RecipeLine> ReadRecipe(SqliteCommand command)
    {
        var lines = new List<RecipeLine>();
        using var reader = command.ExecuteReader();
        while (reader.Read())
        {
            lines.Add(new RecipeLine(reader.GetInt32(0), reader.IsDBNull(1) ? 0 : reader.GetInt32(1)));
        }

        return lines;
    }

    /// <summary>按产物反查发明它的 T1 蓝图。</summary>
    private static int? LoadInventionSourceBlueprint(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int productTypeId)
    {
        using var command = scope.CreateCommand(
            "SELECT blueprint_type_id FROM bp.blueprint_products " +
            "WHERE activity = 'invention' AND product_type_id = $product LIMIT 1");
        command.Transaction = transaction;
        command.Parameters.AddWithValue("$product", productTypeId);
        var value = command.ExecuteScalar();

        // DBNull 表示「有行但值为空」；null 表示无行。两者都不该当成蓝图 id。
        return value is null or DBNull ? null : Convert.ToInt32(value, CultureInfo.InvariantCulture);
    }

    /// <summary>配方 → 整批材料需求。</summary>
    /// <param name="recipe">配方行。</param>
    /// <param name="totalRuns">总作业数：制造 = runs × parallels；发明 = 尝试次数；拷贝 = 份数。</param>
    /// <param name="meLevel">ME 等级；科研活动传 0。</param>
    /// <remarks>
    /// 走领域层的 <see cref="ManufacturingFormulas.CalcMaterialForRuns"/>（已由黄金向量钉住），
    /// 不在这里重写「整批取整 + 单件材料豁免 ME」这两条容易抄错的口径。
    /// </remarks>
    private static IReadOnlyList<MaterialRequirement> ToBatchRequirements(
        IReadOnlyList<RecipeLine> recipe,
        long totalRuns,
        int meLevel)
    {
        if (recipe.Count == 0)
        {
            return [];
        }

        // 领域层收 int 轮数：作业数被 int 截断前先夹到上限（对「要多少料」这个问题，
        // int.MaxValue 轮与更多轮都是「多到不可能」，夹取不会改变实际结论）。
        var runs = (int)Math.Clamp(totalRuns, 1, int.MaxValue);

        var needs = new List<MaterialRequirement>(recipe.Count);
        foreach (var line in recipe)
        {
            var need = ManufacturingFormulas.CalcMaterialForRuns(line.Quantity, meLevel, runs);
            needs.Add(new MaterialRequirement(line.TypeId, need, 0));
        }

        return needs;
    }

    /// <summary>无快照的旧行：按「需求 − 缺口」推导返还量。</summary>
    /// <remarks>
    /// 算不出需求时返回空集合（= 撤了状态但不退料）。**宁可少退也不凭空退**：
    /// 退错数量会直接破坏库存，而少退只影响这一条计划的账面，用户能手工补。
    /// </remarks>
    private static IReadOnlyList<PlanMaterialMovement> DeriveReturns(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        PlanRow plan)
    {
        IReadOnlyList<MaterialRequirement> requirements;
        try
        {
            requirements = ComputeRequirements(scope, transaction, plan);
        }
        catch (UnsupportedRequirementException)
        {
            return [];
        }

        var shortMap = ParseDeductedSnapshot(plan.MaterialShort);
        var returns = new List<PlanMaterialMovement>(requirements.Count);

        foreach (var need in requirements)
        {
            shortMap.TryGetValue(need.TypeId, out var missing);
            var restore = Math.Max(0, need.Need - missing);
            if (restore > 0)
            {
                returns.Add(new PlanMaterialMovement(need.TypeId, need.Need, 0, restore, missing));
            }
        }

        return returns;
    }

    // ── 库存读写 ────────────────────────────────────────────

    /// <summary>从机库扣减，返回**实际扣减量**。</summary>
    /// <remarks>
    /// 不足则扣到 0（不跨负、不报错）—— 这是 v1 <c>deduct_item</c> 的口径：
    /// 强制启动时按实际库存能扣多少扣多少，缺口另行记录，而不是让整次启动失败。
    /// 扣完余量为 0 时删行：留一条 0 数量的记录会让「库存 0」与「没录入过」看起来一样。
    /// </remarks>
    private static long DeductItem(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int hangarId,
        int typeId,
        long quantity)
    {
        if (quantity <= 0)
        {
            return 0;
        }

        long itemId = 0;
        long current = 0;

        using (var probe = scope.CreateCommand(
            "SELECT id, quantity FROM user.inventory_items " +
            "WHERE hangar_id = $hangar AND type_id = $type LIMIT 1"))
        {
            probe.Transaction = transaction;
            probe.Parameters.AddWithValue("$hangar", hangarId);
            probe.Parameters.AddWithValue("$type", typeId);

            using var reader = probe.ExecuteReader();
            if (!reader.Read())
            {
                return 0;
            }

            itemId = reader.GetInt64(0);
            current = reader.GetInt64(1);
        }

        var taken = Math.Min(current, quantity);
        var remaining = current - taken;

        if (remaining <= 0)
        {
            using var delete = scope.CreateCommand("DELETE FROM user.inventory_items WHERE id = $id");
            delete.Transaction = transaction;
            delete.Parameters.AddWithValue("$id", itemId);
            delete.ExecuteNonQuery();
        }
        else
        {
            using var update = scope.CreateCommand(
                "UPDATE user.inventory_items SET quantity = $qty WHERE id = $id");
            update.Transaction = transaction;
            update.Parameters.AddWithValue("$qty", remaining);
            update.Parameters.AddWithValue("$id", itemId);
            update.ExecuteNonQuery();
        }

        return taken;
    }

    /// <summary>把材料加回机库，按加权平均成本合并。</summary>
    /// <remarks>
    /// 必须是**加权平均**而不是覆盖成本：用户以不同价格分两次买入，覆盖成最后一价会让
    /// 「持仓成本」变成「最后一次买入价」，那个数字既不是平均成本也不是任何一次的真实值。
    /// </remarks>
    private static void AddItem(
        EveConnectionScope scope,
        SqliteTransaction transaction,
        int hangarId,
        int typeId,
        long quantity,
        double unitCost)
    {
        if (quantity <= 0)
        {
            return;
        }

        long existingId = 0;
        long oldQuantity = 0;
        double oldCost = 0;

        using (var probe = scope.CreateCommand(
            "SELECT id, quantity, cost_price FROM user.inventory_items " +
            "WHERE hangar_id = $hangar AND type_id = $type LIMIT 1"))
        {
            probe.Transaction = transaction;
            probe.Parameters.AddWithValue("$hangar", hangarId);
            probe.Parameters.AddWithValue("$type", typeId);

            using var reader = probe.ExecuteReader();
            if (reader.Read())
            {
                existingId = reader.GetInt64(0);
                oldQuantity = reader.GetInt64(1);
                oldCost = reader.IsDBNull(2) ? 0 : reader.GetDouble(2);
            }
        }

        var now = DateTime.UtcNow.ToString(TimeFormat, CultureInfo.InvariantCulture);

        if (existingId > 0)
        {
            var total = oldQuantity + quantity;
            var average = total > 0 ? ((oldQuantity * oldCost) + (quantity * unitCost)) / total : 0;

            using var update = scope.CreateCommand(
                "UPDATE user.inventory_items SET quantity = $qty, cost_price = $cost, created_at = $at " +
                "WHERE id = $id");
            update.Transaction = transaction;
            update.Parameters.AddWithValue("$qty", total);
            update.Parameters.AddWithValue("$cost", Math.Round(average, 2));
            update.Parameters.AddWithValue("$at", now);
            update.Parameters.AddWithValue("$id", existingId);
            update.ExecuteNonQuery();
            return;
        }

        using var insert = scope.CreateCommand(
            "INSERT INTO user.inventory_items (hangar_id, type_id, quantity, cost_price, created_at) " +
            "VALUES ($hangar, $type, $qty, $cost, $at)");
        insert.Transaction = transaction;
        insert.Parameters.AddWithValue("$hangar", hangarId);
        insert.Parameters.AddWithValue("$type", typeId);
        insert.Parameters.AddWithValue("$qty", quantity);
        insert.Parameters.AddWithValue("$cost", Math.Round(unitCost, 2));
        insert.Parameters.AddWithValue("$at", now);
        insert.ExecuteNonQuery();
    }

    // ── 快照解析 ────────────────────────────────────────────

    /// <summary>解析 <c>deducted_materials</c> 快照 → {type_id: 数量}。</summary>
    /// <remarks>空串 / 非 JSON / 结构异常一律返回空集合，调用方据此回退旧口径 —— 快照损坏不应阻断撤销。</remarks>
    private static Dictionary<int, long> ParseDeductedSnapshot(string? raw)
    {
        var result = new Dictionary<int, long>();
        if (string.IsNullOrWhiteSpace(raw))
        {
            return result;
        }

        try
        {
            using var document = JsonDocument.Parse(raw);
            if (document.RootElement.ValueKind != JsonValueKind.Object)
            {
                return result;
            }

            foreach (var property in document.RootElement.EnumerateObject())
            {
                if (!int.TryParse(property.Name, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
                {
                    continue;
                }

                if (property.Value.ValueKind == JsonValueKind.Number &&
                    property.Value.TryGetInt64(out var quantity))
                {
                    result[typeId] = quantity;
                }
            }
        }
        catch (JsonException)
        {
            // 快照坏了就按「没有快照」处理：撤销仍要走完，别让一条脏数据把计划锁死。
            return result;
        }

        return result;
    }

    /// <summary>解析 <c>material_cost_snapshot</c> 里的启动单价 → {type_id: 单价}。</summary>
    private static Dictionary<int, double> ParseCostSnapshot(string? raw)
    {
        var result = new Dictionary<int, double>();
        if (string.IsNullOrWhiteSpace(raw))
        {
            return result;
        }

        try
        {
            using var document = JsonDocument.Parse(raw);
            if (document.RootElement.ValueKind != JsonValueKind.Object ||
                !document.RootElement.TryGetProperty("unit", out var unit) ||
                unit.ValueKind != JsonValueKind.Object)
            {
                return result;
            }

            foreach (var property in unit.EnumerateObject())
            {
                if (!int.TryParse(property.Name, NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId))
                {
                    continue;
                }

                if (property.Value.ValueKind == JsonValueKind.Number &&
                    property.Value.TryGetDouble(out var cost))
                {
                    result[typeId] = cost;
                }
            }
        }
        catch (JsonException)
        {
            return result;
        }

        return result;
    }

    /// <summary>状态归一：库里的值一律小写比较（v1 的 .lower() 口径）。</summary>
    private static string Normalize(string? status)
        => (status ?? string.Empty).Trim().ToLowerInvariant();

    // ── 内部类型 ────────────────────────────────────────────

    /// <summary>计划行里与执行有关的快照。</summary>
    /// <remarks>
    /// 用类而不是结构体：调用方靠 <c>row is null</c> 判「行不存在」，而 <c>PlanRow?</c> 在结构体上
    /// 是 <see cref="Nullable{T}"/>，判空之后**不会**把成员访问收窄成底层结构体（需要再写 <c>.Value</c>）。
    /// 用引用类型让「判空」与「解引用」是同一种写法，少一处容易漏掉的解包。
    /// </remarks>
    private sealed record PlanRow(
        string? Status,
        string? Activity,
        int ProductTypeId,
        int Runs,
        int Parallels,
        int MeLevel,
        int MatHangarId,
        string? DeductedMaterials,
        string? MaterialCostSnapshot,
        string? MaterialShort,
        int? DecryptorTypeId);

    /// <summary>配方的一行。</summary>
    private readonly record struct RecipeLine(int TypeId, int Quantity);

    /// <summary>一条材料需求：要多少 + 机库里现在有多少。</summary>
    private readonly record struct MaterialRequirement(int TypeId, long Need, long Owned);

    /// <summary>写进 <c>material_cost_snapshot</c> 的结构（与 v1 的 JSON 形状一致）。</summary>
    private sealed record MaterialCostSnapshot(double Total, Dictionary<string, double> Unit);

    /// <summary>材料需求算不出（口径未移植）。</summary>
    private sealed class UnsupportedRequirementException(string message) : Exception(message);

    /// <inheritdoc />
    public PlanExecutionResult ResetForReuse(long planId)
    {
        if (planId <= 0)
        {
            return PlanExecutionResult.Fail("no_id", "计划无 id", planId);
        }

        try
        {
            using var scope = _database.Acquire(DatabaseAlias.User, DatabaseAlias.Blueprint);
            using var transaction = scope.Connection.BeginTransaction();

            var row = LoadPlan(scope, transaction, planId);
            if (row is null)
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail("not_found", "计划不存在", planId);
            }

            var status = Normalize(row.Status);

            // 只对终态生效：pending 复用无意义，在产复用会丢材料。
            if (!PlanStatus.TerminalStatuses.Contains(status, StringComparer.Ordinal))
            {
                transaction.Rollback();
                return PlanExecutionResult.Fail(
                    "not_terminal",
                    "仅已完成（completed / done）的计划可设为待生产",
                    planId,
                    status);
            }

            // 条件 UPDATE 抢占：并发两次复用只有一次成功。
            using (var command = scope.CreateCommand(ResetSql))
            {
                command.Transaction = transaction;
                command.Parameters.AddWithValue("$id", planId);
                command.Parameters.AddWithValue("$pending", PlanStatus.Pending);
                command.Parameters.AddWithValue("$completed", PlanStatus.Completed);
                command.Parameters.AddWithValue("$done", PlanStatus.Done);

                var affected = command.ExecuteNonQuery();
                if (affected == 0)
                {
                    transaction.Rollback();
                    return PlanExecutionResult.Fail(
                        "concurrent",
                        "计划状态在操作过程中被改变，请刷新后重试",
                        planId,
                        status);
                }
            }

            // 清空蓝图占用：复用的第二轮要重新绑蓝图，留着旧绑定会让 BPC 被永久占用。
            using (var unbind = scope.CreateCommand(
                "DELETE FROM user.plan_blueprint_bindings WHERE plan_id = $id"))
            {
                unbind.Transaction = transaction;
                unbind.Parameters.AddWithValue("$id", planId);
                unbind.ExecuteNonQuery();
            }

            transaction.Commit();

            return PlanExecutionResult.Success(
                "ok",
                "已重置为待生产",
                planId,
                status,
                PlanStatus.Pending);
        }
        catch (SqliteException ex)
        {
            return PlanExecutionResult.Fail("write_failed", "写入失败：" + ex.Message, planId);
        }
    }

    /// <summary>复用的重置语句。</summary>
    /// <remarks>
    /// <para>
    /// **9 个字段一个都不能少**（v1 reset_plan_for_reuse 的口径）。各字段清空的理由：
    /// </para>
    /// <list type="bullet">
    /// <item><description><c>started_at</c> / <c>completed_at</c>：新一轮的开始与结束时间。</description></item>
    /// <item><description><c>deposited</c>：成品是否已入库的标记。</description></item>
    /// <item><description><c>material_short</c>：上一轮的材料缺口审计。</description></item>
    /// <item><description><c>deducted_materials</c>：上一轮扣了哪些料 —— 不清会让新一轮撤销时退错数量。</description></item>
    /// <item><description><c>material_cost_snapshot</c>：上一轮的启动单价 —— 不清会让「复用后未启动就下线」误用旧成本。</description></item>
    /// <item><description><c>actual_output_runs</c>：**最容易漏的一个**。v1 注释：「不清它，
    /// 待下线判定会认为已回填过，复用的第二轮不再弹回填窗，产出/成本还会沿用上一轮的旧值」。</description></item>
    /// <item><description><c>bp_attempt_short</c>：上一轮的流程缺口审计 —— 不清会被当成「本轮缺口」展示。</description></item>
    /// <item><description><c>assigned_blueprint_id</c>：单列镜像，与绑定表一起清。</description></item>
    /// </list>
    /// </remarks>
    private const string ResetSql =
        "UPDATE user.production_plans SET" +
        "  status = $pending, started_at = NULL, completed_at = NULL," +
        "  deposited = 0, material_short = '', deducted_materials = ''," +
        "  material_cost_snapshot = '', actual_output_runs = NULL, bp_attempt_short = NULL," +
        "  assigned_blueprint_id = NULL" +
        " WHERE id = $id AND status IN ($completed, $done)";
}
