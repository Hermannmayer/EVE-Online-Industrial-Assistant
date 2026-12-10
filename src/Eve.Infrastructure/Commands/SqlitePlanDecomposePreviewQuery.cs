using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Domain.Formulas;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Commands;

/// <summary>Preview a parent plan's self-made child plans.</summary>
/// <remarks>
/// <para>
/// Quantities come from <see cref="ManufacturingFormulas.CalcMaterialPerRun"/> -- the same
/// helper the plan page uses -- so the preview cannot drift from what the plan already costs.
/// Recomputing the formula here would be a second implementation, and the two would disagree
/// the first time ME handling changed.
/// </para>
/// <para>
/// Runs are rounded up: a component that needs 7 units and produces 2 per run needs 4 runs.
/// Rounding down would leave the parent short of components, which fails only later, at
/// delivery time.
/// </para>
/// </remarks>
public sealed class SqlitePlanDecomposePreviewQuery : IPlanDecomposePreviewQuery
{
    private readonly EveDatabase _database;
    private readonly IBlueprintQuery _blueprints;

    /// <summary>Create the preview.</summary>
    /// <param name="database">Database hub.</param>
    /// <param name="blueprints">Blueprint recipe lookup.</param>
    public SqlitePlanDecomposePreviewQuery(EveDatabase database, IBlueprintQuery blueprints)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(blueprints);
        _database = database;
        _blueprints = blueprints;
    }

    /// <inheritdoc />
    public DecomposePreview Preview(long parentPlanId, IReadOnlyCollection<int>? selfMadeTypeIds = null)
    {
        var notes = new List<string>();

        ParentRow? parent;
        try
        {
            parent = LoadParent(parentPlanId);
        }
        catch (SqliteException ex)
        {
            return new DecomposePreview(parentPlanId, string.Empty, 0, [],
                ["读取父计划失败：" + ex.Message]);
        }

        if (parent is null)
        {
            return new DecomposePreview(parentPlanId, string.Empty, 0, [], ["计划不存在。"]);
        }

        var recipe = _blueprints.FindByProduct(parent.ProductTypeId);
        if (recipe is null)
        {
            return new DecomposePreview(
                parentPlanId,
                parent.Name,
                parent.ProductTypeId,
                [],
                ["读不到该产物的制造配方，无法拆解。"]);
        }

        if (recipe.Materials.Count == 0)
        {
            return new DecomposePreview(
                parentPlanId,
                parent.Name,
                parent.ProductTypeId,
                [],
                ["该蓝图的材料清单为空。"]);
        }

        var children = new List<DecomposeChildPreview>();
        var totalMultiplier = (long)Math.Max(parent.Runs, 0) * Math.Max(parent.Parallels, 1);

        foreach (var material in recipe.Materials)
        {
            if (selfMadeTypeIds is { Count: > 0 } && !selfMadeTypeIds.Contains(material.MaterialTypeId))
            {
                continue;
            }

            var perRun = ManufacturingFormulas.CalcMaterialPerRun(
                material.Quantity,
                material.Wastefactor,
                parent.MeLevel);
            var needed = (long)perRun * totalMultiplier;

            var childRecipe = _blueprints.FindByProduct(material.MaterialTypeId);
            var outputPerRun = childRecipe?.Product.Quantity ?? 0;

            if (outputPerRun <= 0)
            {
                // 没有配方的材料只能外购。列出来让人看到，但标成不可拆。
                if (selfMadeTypeIds is { Count: > 0 })
                {
                    children.Add(new DecomposeChildPreview(
                        material.MaterialTypeId,
                        NameOf(material.MaterialTypeId),
                        needed,
                        0,
                        0,
                        false));
                }
                else
                {
                    notes.Add($"{NameOf(material.MaterialTypeId)} 没有配方，只能外购。");
                }

                continue;
            }

            var runs = (int)Math.Ceiling(needed / (double)outputPerRun);
            children.Add(new DecomposeChildPreview(
                material.MaterialTypeId,
                NameOf(material.MaterialTypeId),
                needed,
                outputPerRun,
                runs,
                true));
        }

        if (children.Count == 0)
        {
            notes.Add("勾选的组件里没有可自制的。");
        }

        return new DecomposePreview(
            parentPlanId,
            parent.Name,
            parent.ProductTypeId,
            children,
            notes);
    }

    private ParentRow? LoadParent(long planId)
    {
        using var scope = _database.AcquireReadOnly(DatabaseAlias.User);
        using var command = scope.CreateCommand(
            "SELECT product_type_id, COALESCE(product_name, ''), runs, parallels, me_level " +
            "FROM production_plans WHERE id = $id");
        command.Parameters.AddWithValue("$id", planId);

        using var reader = command.ExecuteReader();
        return reader.Read()
            ? new ParentRow(
                reader.GetInt32(0),
                reader.GetString(1),
                reader.GetInt32(2),
                reader.GetInt32(3),
                reader.GetInt32(4))
            : null;
    }

    private string NameOf(int typeId)
    {
        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.Ref);
            using var command = scope.CreateCommand(
                "SELECT COALESCE(zh_name, en_name, CAST(type_id AS TEXT)) FROM item WHERE type_id = $id");
            command.Parameters.AddWithValue("$id", typeId);
            var value = command.ExecuteScalar();
            return value?.ToString() ?? $"#{typeId}";
        }
        catch (SqliteException)
        {
            return $"#{typeId}";
        }
    }

    private sealed record ParentRow(int ProductTypeId, string Name, int Runs, int Parallels, int MeLevel);
}
