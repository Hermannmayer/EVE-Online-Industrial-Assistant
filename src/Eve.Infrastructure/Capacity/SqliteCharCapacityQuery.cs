using Eve.Application.Capacity;
using Eve.Domain.Capacity;
using Eve.Infrastructure.Data;
using Eve.Infrastructure.Skills;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Capacity;

/// <summary>Industry line capacity per character (SQLite).</summary>
/// <remarks>
/// <para>
/// A plan occupies <c>parallels</c> lines -- <c>runs</c> is how many jobs each line runs and
/// does not add lines. Summing <c>runs</c> here would overstate usage by an order of
/// magnitude.
/// </para>
/// <para>
/// Characters with nothing queued are still listed, with zero usage and their full cap:
/// the point of the panel is to show who has spare lines.
/// </para>
/// </remarks>
public sealed class SqliteCharCapacityQuery : ICharCapacityQuery
{
    /// <summary>Statuses that occupy a line on the dashboard: jobs actually running.</summary>
    private static readonly string[] RunningStatuses = ["in_progress", "running"];

    /// <summary>Statuses that occupy a line on the industry page: also queued and awaiting delivery.</summary>
    private static readonly string[] PlannedStatuses = ["pending", "in_progress", "running", "ready"];

    private readonly EveDatabase _database;
    private readonly CharConfigReader? _characters;

    /// <summary>Create the query.</summary>
    /// <param name="database">Database gateway.</param>
    /// <param name="characters">Character config reader; null means every cap is the base 1.</param>
    public SqliteCharCapacityQuery(EveDatabase database, CharConfigReader? characters = null)
    {
        ArgumentNullException.ThrowIfNull(database);
        _database = database;
        _characters = characters;
    }

    /// <inheritdoc />
    public IReadOnlyList<CharCapacityRow> ListAll(bool includePlanned = true)
    {
        var statuses = includePlanned ? PlannedStatuses : RunningStatuses;
        var (usage, ready) = LoadPlans(statuses);

        // 配置里登记的角色一个不落，再把「有计划但没登记」的补进来 ——
        // 只看配置会漏掉那些人的占用，只看计划会漏掉所有人的空闲线。
        var names = new List<string>(_characters?.ListCharacters() ?? []);
        foreach (var name in usage.Keys)
        {
            if (!names.Contains(name, StringComparer.Ordinal))
            {
                names.Add(name);
            }
        }

        var rows = new List<CharCapacityRow>(names.Count);
        foreach (var name in names)
        {
            var skills = _characters?.Load(name).Skills;
            var lines = new List<CharLineUsage>(CapacityLine.All.Length);
            foreach (var line in CapacityLine.All)
            {
                var used = usage.TryGetValue(name, out var perLine) && perLine.TryGetValue(line, out var count)
                    ? count
                    : 0;
                lines.Add(new CharLineUsage(line, used, CapacityLine.MaxLines(line, skills)));
            }

            rows.Add(new CharCapacityRow(
                name,
                lines,
                ready.TryGetValue(name, out var readyCount) ? readyCount : 0));
        }

        return rows;
    }

    /// <summary>Aggregate plans into per-character, per-line counts.</summary>
    /// <param name="statuses">Statuses that count as occupying a line.</param>
    /// <returns>Usage by character and line, plus the awaiting-delivery count.</returns>
    private (Dictionary<string, Dictionary<string, int>> Usage, Dictionary<string, int> Ready) LoadPlans(string[] statuses)
    {
        var usage = new Dictionary<string, Dictionary<string, int>>(StringComparer.Ordinal);
        var ready = new Dictionary<string, int>(StringComparer.Ordinal);

        try
        {
            using var scope = _database.AcquireReadOnly(DatabaseAlias.User);

            // status 与 activity 都是固定枚举，用参数传而不是拼进 SQL。
            var placeholders = string.Join(", ", statuses.Select((_, i) => "$s" + i));
            using var command = scope.CreateCommand(
                "SELECT COALESCE(char_name, ''), status, COALESCE(activity, ''), COALESCE(parallels, 0) " +
                $"FROM production_plans WHERE status IN ({placeholders})");

            for (var i = 0; i < statuses.Length; i++)
            {
                command.Parameters.AddWithValue("$s" + i, statuses[i]);
            }

            using var reader = command.ExecuteReader();
            while (reader.Read())
            {
                var name = reader.GetString(0);
                var status = reader.GetString(1);
                var activity = reader.GetString(2);
                var parallels = Math.Max(0, reader.GetInt32(3));

                var line = CapacityLine.ForCategory(activity);
                if (!usage.TryGetValue(name, out var perLine))
                {
                    usage[name] = perLine = new Dictionary<string, int>(StringComparer.Ordinal);
                }

                perLine[line] = perLine.TryGetValue(line, out var current) ? current + parallels : parallels;

                // 待下线独立计数：它不属于任何线型上限，但用户最关心「有多少等着我去下线」。
                if (string.Equals(status, "ready", StringComparison.Ordinal))
                {
                    ready[name] = ready.TryGetValue(name, out var count) ? count + 1 : 1;
                }
            }
        }
        catch (SqliteException)
        {
            // 库读不到时退回「全部未占用 + 全部基础上限」，面板照常渲染。
        }

        return (usage, ready);
    }
}