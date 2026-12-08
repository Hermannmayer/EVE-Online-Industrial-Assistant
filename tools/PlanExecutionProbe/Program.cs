using System.Globalization;
using System.Text;
using Eve.Application.Commands;
using Eve.Infrastructure.Commands;
using Eve.Infrastructure.Data;

namespace PlanExecutionProbe;

/// <summary>
/// 计划执行写路径的真库验证器：**只对 user.db 的副本**跑，绝不碰原始库。
/// </summary>
/// <remarks>
/// 用真实库副本而不是造数据，是因为这套代码的坑几乎全在真实数据形状上：
/// 制造行的 blueprint_type_id 是 NULL、发明要从产物反查 T1、材料量正好等于库存
/// （扣完即删行）。假数据里这些都构造不出「刚好够」的边界。
/// </remarks>
internal static class Program
{
    private static int Main(string[] args)
    {
        if (args.Length < 1)
        {
            Console.Error.WriteLine("用法: PlanExecutionProbe <数据目录> [场景]");
            return 2;
        }

        var dataRoot = args[0];
        var databasePaths = new EveDatabasePaths(
            Path.Combine(dataRoot, "database", "reference.db"),
            Path.Combine(dataRoot, "database", "market.db"),
            Path.Combine(dataRoot, "database", "user.db"),
            Path.Combine(dataRoot, "database", "blueprint.db"));

        using var database = new EveDatabase(databasePaths);
        var command = new SqlitePlanExecutionCommand(database);

        switch (args.Length > 1 ? args[1] : "all")
        {
            case "start-478":
                StartScenario(command, "start-478", 478, null, allowShort: false);
                break;
            case "start-480-short":
                StartScenario(command, "start-480-short", 480, null, allowShort: false);
                break;
            case "start-480-forced":
                StartScenario(command, "start-480-forced", 480, null, allowShort: true);
                break;
            case "start-again":
                StartScenario(command, "start-again", 478, null, allowShort: false);
                break;
            case "start-no-hangar":
                StartScenario(command, "start-no-hangar", 478, 0, allowShort: false);
                break;
            case "start-trigger-abort":
                StartScenario(command, "start-trigger-abort", 478, null, allowShort: false);
                break;
            case "complete-478":
                CompleteScenario(command, 478);
                break;
            case "complete-ready-460":
                CompleteScenario(command, 460);
                break;
            case "complete-pending-479":
                CompleteScenario(command, 479);
                break;
            case "cancel-478":
                CancelScenario(command, 478);
                break;
            case "cancel-ready-460":
                CancelScenario(command, 460);
                break;
            case "cancel-pending-479":
                CancelScenario(command, 479);
                break;
            case "cancel-trigger-abort":
                CancelScenario(command, 460);
                break;
            case "start-then-complete":
                StartScenario(command, "start-478", 478, null, allowShort: false);
                CompleteScenario(command, 478);
                break;
            case "start-then-cancel":
                StartScenario(command, "start-478", 478, null, allowShort: false);
                CancelScenario(command, 478);
                break;
            default:
                Console.Error.WriteLine("未知场景: " + args[1]);
                return 2;
        }

        return 0;
    }

    private static void StartScenario(
        IPlanExecutionCommand command,
        string label,
        long planId,
        int? hangar,
        bool allowShort)
    {
        var result = command.Start(planId, hangar, allowShort);
        Report(label, result);
    }

    private static void CompleteScenario(IPlanExecutionCommand command, long planId)
    {
        var result = command.Complete(planId);
        Report("complete-" + planId.ToString(CultureInfo.InvariantCulture), result);
    }

    private static void CancelScenario(IPlanExecutionCommand command, long planId)
    {
        var result = command.Cancel(planId);
        Report("cancel-" + planId.ToString(CultureInfo.InvariantCulture), result);
    }

    private static void Report(string label, PlanExecutionResult result)
    {
        var text = new StringBuilder();
        text.AppendLine("SCENARIO " + label);
        text.AppendLine("  ok=" + result.Ok
            + " code=" + result.Code
            + " plan=" + result.PlanId.ToString(CultureInfo.InvariantCulture));
        text.AppendLine("  status: " + (result.StatusBefore ?? "<null>") + " -> " + (result.StatusAfter ?? "<null>"));
        text.AppendLine("  message=" + result.Message);
        text.AppendLine("  materialCost=" + result.MaterialCost.ToString("0.##", CultureInfo.InvariantCulture));

        if (result.Materials is { Count: > 0 })
        {
            foreach (var line in result.Materials)
            {
                text.AppendLine("    type=" + line.TypeId.ToString(CultureInfo.InvariantCulture)
                    + " need=" + line.Need.ToString(CultureInfo.InvariantCulture)
                    + " owned=" + line.Owned.ToString(CultureInfo.InvariantCulture)
                    + " delta=" + line.Delta.ToString(CultureInfo.InvariantCulture)
                    + " missing=" + line.Missing.ToString(CultureInfo.InvariantCulture));
            }
        }
        else
        {
            text.AppendLine("    (no material lines)");
        }

        Console.WriteLine(text.ToString());
    }
}
