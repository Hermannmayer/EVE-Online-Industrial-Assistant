using System.Globalization;
using Eve.Application.Queries;
using Eve.Domain.Bom;
using Eve.Domain.Formulas;
using Eve.Domain.Plans;
using Eve.Domain.Skills;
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
    private readonly Eve.Application.Settings.IHangarConfigService? _hangars;
    private readonly Eve.Application.Settings.IAppSettingsStore? _settings;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database.</param>
    /// <param name="blueprints">Recipe reader.</param>
    /// <param name="prices">Price lookup.</param>
    /// <param name="characters">Character config reader for fee rates; null assumes no skills.</param>
    public SqlitePlanRecalcQuery(
        EveDatabase database,
        IBlueprintReader blueprints,
        IMarketPriceQuery prices,
        CharConfigReader? characters = null,
        Eve.Application.Settings.IHangarConfigService? hangars = null,
        Eve.Application.Settings.IAppSettingsStore? settings = null)
    {
        _database = database;
        _blueprints = blueprints;
        _prices = prices;
        _characters = characters;
        _hangars = hangars;
        _settings = settings;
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
        var teLevel = stored.TeLevel;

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
        // Production time depends on Industry skills and TE as well as the blueprint's
        // base time. Using the raw base time would make every plan look far slower than
        // it is, and ISK/hour correspondingly too low.
        var secondsPerRun = ProductionSecondsPerRun(
            recipe.Value.BlueprintTypeId,
            teLevel,
            _characters?.Load());
        var hoursPerRun = secondsPerRun / 3600.0;

        // Fees come from the character config, not from defaults: sales tax depends on
        // Accounting and the broker fee on Broker Relations plus standings. Guessing
        // these would shift every profit figure by up to ten percent.
        var character = _characters?.Load() ?? CharacterConfig.Empty;
        var feeRate = character.TotalFeeRate() / 100.0;
        var feesPerRun = revenuePerRun * feeRate;

        // 结构材料减免与真实税率。此前写死 1.0（= 无减免），
        // 用建筑的人材料成本系统性偏高。机库取设置里的「默认材料机库」。
        var multipliers = _hangars?.GetMultipliers(_settings?.Load().DefaultMaterialHangarId)
            ?? Eve.Application.Settings.HangarMultipliers.Unconfigured;

        var input = new PlanMetricsInput(
            RevenuePerRun: revenuePerRun,
            FeesPerRun: feesPerRun,
            Materials: lines,
            Runs: runs,
            Parallels: parallels,
            BlueprintMe: me,
            StructureMaterialSaving: multipliers.Material,
            ProfitPerRun: revenuePerRun - materialCostPerRun - feesPerRun,
            MaterialCostPerRun: materialCostPerRun,
            HoursPerRun: hoursPerRun);

        return new PlanRecalcResult(planId, true, null, PlanMetrics.CalculateTotals(input));
    }

    private PlanRow? LoadPlan(long planId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand("""
            SELECT product_type_id, runs, parallels, me_level, te_level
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
            reader.IsDBNull(3) ? 0 : reader.GetInt32(3),
            reader.IsDBNull(4) ? 0 : reader.GetInt32(4));
    }

    /// <summary>Single-run job time in seconds, with skills and TE applied.</summary>
    /// <param name="blueprintTypeId">Blueprint type id.</param>
    /// <param name="teLevel">Time efficiency level.</param>
    /// <param name="character">Character config; null assumes no skills.</param>
    /// <returns>Seconds per run; 0 when the blueprint records no time.</returns>
    /// <remarks>
    /// Mirrors v1: the base time is scaled by Industry, Advanced Industry and the TE level,
    /// then by the blueprint's required skills. Applying only the base time would make a
    /// plan with a maxed character look roughly twice as slow as it is.
    /// </remarks>
    private double ProductionSecondsPerRun(int blueprintTypeId, int teLevel, CharacterConfig? character)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.Blueprint);
        using var command = scope.CreateCommand("""
            SELECT COALESCE(time, 0) FROM bp.blueprint_activities
            WHERE blueprint_type_id = $id AND activity = 'manufacturing'
            """);
        command.Parameters.AddWithValue("$id", blueprintTypeId);

        var value = command.ExecuteScalar();
        var baseSeconds = value is null or DBNull ? 0 : Convert.ToInt32(value, CultureInfo.InvariantCulture);
        if (baseSeconds <= 0)
        {
            return 0;
        }

        var skills = character?.Skills ?? new Dictionary<string, int>(StringComparer.Ordinal);
        return ManufacturingFormulas.CalcProductionTime(
            baseSeconds,
            SkillLevel(skills, SkillKeys.Industry),
            SkillLevel(skills, SkillKeys.AdvancedIndustry),
            teLevel,
            1.0,
            null);
    }

    private static int SkillLevel(IReadOnlyDictionary<string, int> skills, string key)
        => skills.TryGetValue(key, out var level) ? Math.Max(level, 0) : 0;
    private readonly record struct PlanRow(int ProductTypeId, int Runs, int Parallels, int MeLevel, int TeLevel);
}