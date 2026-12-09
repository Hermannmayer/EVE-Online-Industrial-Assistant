using Eve.Application.Commands;
using Eve.Application.Queries;

namespace Eve.Infrastructure.Commands;

/// <summary>Plan editing with an automatic recalculation.</summary>
/// <remarks>Writes user.production_plans only, through the repository whitelist.</remarks>
public sealed class SqlitePlanEditCommand : IPlanEditCommand
{
    private readonly IPlanRepository _repository;
    private readonly IPlanRecalcQuery _recalc;

    /// <summary>Create the command.</summary>
    /// <param name="repository">Plan writer.</param>
    /// <param name="recalc">Recalculation query.</param>
    public SqlitePlanEditCommand(IPlanRepository repository, IPlanRecalcQuery recalc)
    {
        _repository = repository;
        _recalc = recalc;
    }

    /// <inheritdoc />
    public EditPlanResult Apply(EditPlanCommand command)
    {
        ArgumentNullException.ThrowIfNull(command);

        // Field edits first: the recalculation reads the stored row, so it must see the
        // new runs and ME to produce numbers that match them.
        var fields = new Dictionary<string, object?>(StringComparer.Ordinal);
        if (command.Runs is { } runs && runs > 0)
        {
            fields["runs"] = runs;
        }

        if (command.Parallels is { } parallels && parallels > 0)
        {
            fields["parallels"] = parallels;
        }

        if (command.MeLevel is { } me)
        {
            fields["me_level"] = Math.Clamp(me, 0, 10);
        }

        if (command.TeLevel is { } te)
        {
            fields["te_level"] = Math.Clamp(te, 0, 20);
        }

        if (command.Notes is not null)
        {
            fields["notes"] = command.Notes;
        }

        if (command.CharacterName is not null)
        {
            fields["char_name"] = command.CharacterName;
        }

        if (command.MatHangarId is { } matHangar)
        {
            fields["mat_hangar_id"] = matHangar;
        }

        if (command.DepositHangarId is { } depositHangar)
        {
            fields["deposit_hangar_id"] = depositHangar;
        }

        if (command.DecryptorTypeId is { } decryptor)
        {
            fields["decryptor_type_id"] = decryptor;
        }

        if (command.SuccessRate is { } successRate)
        {
            fields["success_rate"] = successRate;
        }

        if (command.ResearchTargetLevel is { } targetLevel)
        {
            fields["research_target_level"] = targetLevel;
        }

        if (fields.Count == 0)
        {
            return new EditPlanResult(true, "没有需要修改的字段。", false, "未改动任何字段");
        }

        if (!_repository.Update(command.PlanId, fields))
        {
            return new EditPlanResult(false, "保存失败：计划不存在或字段不被允许。", false, "写入未成功");
        }

        // Recalculate from the row as just written, then persist the derived columns. Doing
        // this in the same call is what keeps "runs doubled, profit unchanged" impossible.
        var recalc = _recalc.Recalculate(command.PlanId);
        if (!recalc.Ok || recalc.Totals is null)
        {
            // The edit stands: a missing price must not block a field change the user can
            // make without it. The reason is surfaced so the stale numbers are explained.
            return new EditPlanResult(
                true,
                "已保存，但未能重算：" + (recalc.Reason ?? "原因未知")
                    + "。派生数字仍是旧值。",
                false,
                recalc.Reason);
        }

        var totals = recalc.Totals;
        var derived = new Dictionary<string, object?>(StringComparer.Ordinal)
        {
            ["material_cost"] = totals.MaterialCost,
            ["profit"] = totals.Profit,
            ["margin"] = totals.MarginPercent,
            ["market_margin"] = totals.MarginPercent,
            ["personal_margin"] = totals.MarginPercent,
            ["calculated_time"] = totals.TimeSeconds,
            ["iskph"] = totals.IskPerHour,
            ["daily_output"] = totals.DailyOutput,
        };

        if (!_repository.Update(command.PlanId, derived))
        {
            return new EditPlanResult(true, "已保存，但派生字段写回失败。", false, "写回失败");
        }

        return new EditPlanResult(
            true,
            $"已保存并按当前市价重算：利润 {totals.Profit:N0} ISK，利润率 {totals.MarginPercent:N1}%。",
            true,
            null,
            totals);
    }
}