using System.Globalization;
using Eve.Application.Queries;
using Eve.Domain.Bom;
using Eve.Domain.Plans;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Skills;

namespace Eve.Infrastructure.Queries;

/// <summary>Plan recalculation (SQLite).</summary>
/// <remarks>Reads plans, recipes and prices; writes nothing.</remarks>
public sealed class SqlitePlanRecalcQuery : IPlanRecalcQuery
{
    private readonly EveDatabase _database;
    private readonly IBlueprintReader _blueprints;
    private readonly IMarketPriceQuery _prices;
    private readonly CharConfigReader? _characters;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    /// <param name="blueprints">Recipe reader.</param>
    /// <param name="prices">Price lookup.</param>
    /// <param name="characters">Character config reader for fee rates; null assumes no skills.</param>
    public SqlitePlanRecalcQuery(
        EveDatabase database,
        IBlueprintReader blueprints,
        IMarketPriceQuery prices,
        CharConfigReader? characters = null)
    {
        _database = database;
        _blueprints = blueprints;
        _prices = prices;
        _characters = characters;
    }

    /// <inheritdoc />
    public PlanRecalcResult Recalculate(
        long planId,
        int regionId = 10000002,
        int? runsOverride = null,
        int? parallelsOverride = null,
        int? meOverride = null)
    {
        var plan = LoadPlan(planId);
        if (plan is null)
        {
            return new PlanRecalcResult(planId, false, "计划不存在", null);
        }

        var stored = plan.Value;
        var runs = Math.Max(runsOverride ?? stored.Runs, 1);
        var parallels = Math.Max(parallelsOverride ?? stored.Parallels, 1);
        var me = Math.Clamp(meOverride ?? stored.MeLevel, 0, 10);

        var recipe = _blueprints.Product(stored.ProductTypeId);
        if (recipe is null)
        {
            return new PlanRecalcResult(planId, false, "该产物没有制造蓝图", null);
        }

        var materials = _blueprints.Materials(recipe.Value.BlueprintTypeId);
        if (materials.Count == 0)
        {
            return new PlanRecalcResult(planId, false, "蓝图没有材料记录", null);
        }

        var typeIds = materials.Select(m => m.MaterialTypeId).Append(stored.ProductTypeId).ToList();
        var quotes = _prices.GetMany(typeIds, regionId).ToDictionary(q => q.TypeId);

        var lines = new List<PlanMaterialLine>(materials.Count);
        foreach (var material in materials)
        {
            if (!quotes.TryGetValue(material.MaterialTypeId, out var quote) || quote.SellPrice is not > 0)
            {
                return new PlanRecalcResult(
                    planId,
                    false,
                    $"材料 {material.MaterialTypeId} 没有市价",
                    null);
            }

            lines.Add(new PlanMaterialLine(
                TypeId: material.MaterialTypeId,
                QtyPerRun: material.Quantity,
                TotalQty: null,
                UnitPrice: quote.SellPrice.Value,
                BaseQty: material.Quantity,
                Wastefactor: material.Wastefactor));
        }

        if (!quotes.TryGetValue(stored.ProductTypeId, out var productQuote) || productQuote.SellPrice is not > 0)
        {
            return new PlanRecalcResult(planId, false, "产物没有市价", null);
        }

        var outputPerRun = Math.Max(recipe.Value.PerRunOutput, 1);
        var revenuePerRun = productQuote.SellPrice.Value * outputPerRun;
        var materialCostPerRun = lines.Sum(l => l.QtyPerRun * l.UnitPrice);
        var hoursPerRun = EstimateHoursPerRun(recipe.Value.BlueprintTypeId);

        // Fees come from the character config, not from defaults: sales tax depends on
        // Accounting and the broker fee on Broker Relations plus standings. Guessing
        // these would shift every profit figure by up to ten percent.
        var character = _characters?.Load() ?? CharacterConfig.Empty;
        var feeRate = character.TotalFeeRate() / 100.0;
        var feesPerRun = revenuePerRun * feeRate;

        var input = new PlanMetricsInput(
            RevenuePerRun: revenuePerRun,
            FeesPerRun: feesPerRun,
            Materials: lines,
            Runs: runs,
            Parallels: parallels,
            BlueprintMe: me,
            StructureMaterialSaving: 1.0,
            ProfitPerRun: revenuePerRun - materialCostPerRun - feesPerRun,
            MaterialCostPerRun: materialCostPerRun,
            HoursPerRun: hoursPerRun);

        return new PlanRecalcResult(planId, true, null, PlanMetrics.CalculateTotals(input));
    }

    private PlanRow? LoadPlan(long planId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand("""
            SELECT product_type_id, runs, parallels, me_level
            FROM user.production_plans WHERE id = $id
            """);
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        if (!reader.Read())
        {
            return null;
        }

        return new PlanRow(
            reader.GetInt32(0),
            reader.IsDBNull(1) ? 1 : reader.GetInt32(1),
            reader.IsDBNull(2) ? 1 : reader.GetInt32(2),
            reader.IsDBNull(3) ? 0 : reader.GetInt32(3));
    }

    /// <summary>Single-run job time in hours.</summary>
    /// <param name="blueprintTypeId">Blueprint type id.</param>
    /// <returns>Hours; 0 when the blueprint has no time recorded.</returns>
    /// <remarks>
    /// TE is not applied here. The stored <c>calculated_time</c> already has it baked in,
    /// and re-applying a guessed TE would drift from what the plan table shows.
    /// </remarks>
    private double EstimateHoursPerRun(int blueprintTypeId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var command = scope.CreateCommand("""
            SELECT COALESCE(time, 0) FROM bp.blueprint_activities
            WHERE blueprint_type_id = $id AND activity = 'manufacturing'
            """);
        command.Parameters.AddWithValue("$id", blueprintTypeId);

        var value = command.ExecuteScalar();
        var seconds = value is null or DBNull ? 0 : Convert.ToInt32(value, CultureInfo.InvariantCulture);
        return seconds > 0 ? seconds / 3600.0 : 0;
    }

    private readonly record struct PlanRow(int ProductTypeId, int Runs, int Parallels, int MeLevel);
}