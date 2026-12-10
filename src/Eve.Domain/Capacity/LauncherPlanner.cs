namespace Eve.Domain.Capacity;

/// <summary>A free line on one character.</summary>
/// <param name="Character">Character name.</param>
/// <param name="Line">Line type: manufacturing, research or reaction.</param>
/// <param name="Free">Lines not occupied.</param>
public sealed record LauncherSlot(string Character, string Line, int Free);

/// <summary>A plan that could be started.</summary>
/// <param name="PlanId">Plan id.</param>
/// <param name="Name">Product name, for display.</param>
/// <param name="Character">Character the plan is assigned to, if any.</param>
/// <param name="Activity">Plan activity, used to pick the line type.</param>
/// <param name="IskPerHour">Profit per hour, used to rank.</param>
public sealed record LauncherCandidate(
    long PlanId,
    string Name,
    string? Character,
    string? Activity,
    double IskPerHour);

/// <summary>A candidate matched to a free line.</summary>
/// <param name="PlanId">Plan id.</param>
/// <param name="Name">Product name.</param>
/// <param name="Character">Character the line belongs to.</param>
/// <param name="Line">Line type.</param>
/// <param name="IskPerHour">Profit per hour.</param>
public sealed record LauncherAssignment(
    long PlanId,
    string Name,
    string Character,
    string Line,
    double IskPerHour);

/// <summary>A candidate that could not be placed, and why.</summary>
/// <param name="Candidate">The candidate.</param>
/// <param name="Reason">Why it was left out.</param>
public sealed record LauncherSkip(LauncherCandidate Candidate, string Reason);

/// <summary>The launcher's decision.</summary>
/// <param name="Assignments">Candidates matched to lines, best first.</param>
/// <param name="Skipped">Candidates left out.</param>
public sealed record LauncherResult(
    IReadOnlyList<LauncherAssignment> Assignments,
    IReadOnlyList<LauncherSkip> Skipped);

/// <summary>Matches pending plans to free industry lines.</summary>
/// <remarks>
/// <para>
/// Greedy by ISK per hour, which is what the launcher is for: when more plans are ready than
/// there are lines, the question is "which of these should I run now", and the answer should
/// not depend on the order the plans happen to be stored in.
/// </para>
/// <para>
/// A plan goes to its own character first. Moving a plan to another character is legal in the
/// game but changes who has to haul the materials, so it is only done when the assigned
/// character has no free line of the right type.
/// </para>
/// <para>
/// Line type comes from the plan's activity, and an activity this program does not recognise
/// is skipped with a reason rather than being assumed to be manufacturing: guessing would put
/// a research job on a manufacturing line, which cannot be started at all.
/// </para>
/// </remarks>
public static class LauncherPlanner
{
    /// <summary>Line type for a plan activity, or null when unrecognised.</summary>
    /// <param name="activity">Stored activity value.</param>
    /// <returns>One of <see cref="CapacityLine"/>'s values, or null.</returns>
    /// <remarks>
    /// v1's activities are <c>manufacturing</c>, <c>copying</c>, <c>invention</c> and the
    /// <c>researching_*</c> family; all the non-manufacturing ones occupy research lines.
    /// </remarks>
    public static string? LineOf(string? activity)
    {
        var value = activity?.Trim().ToLowerInvariant();
        if (string.IsNullOrEmpty(value))
        {
            return null;
        }

        if (value == "manufacturing")
        {
            return CapacityLine.Manufacturing;
        }

        if (value == "reaction")
        {
            return CapacityLine.Reaction;
        }

        if (value.StartsWith("researching", StringComparison.Ordinal)
            || value == "copying"
            || value == "invention")
        {
            return CapacityLine.Research;
        }

        return null;
    }

    /// <summary>Match candidates to slots.</summary>
    /// <param name="slots">Free lines. Entries with a non-positive count are ignored.</param>
    /// <param name="candidates">Plans that could be started.</param>
    /// <returns>Assignments best-first, plus the candidates left out.</returns>
    public static LauncherResult Plan(
        IReadOnlyList<LauncherSlot> slots,
        IReadOnlyList<LauncherCandidate> candidates)
    {
        ArgumentNullException.ThrowIfNull(slots);
        ArgumentNullException.ThrowIfNull(candidates);

        var remaining = slots
            .Where(slot => slot.Free > 0)
            .GroupBy(slot => (slot.Character, slot.Line))
            .ToDictionary(group => group.Key, group => group.Sum(slot => slot.Free));

        var assignments = new List<LauncherAssignment>();
        var skipped = new List<LauncherSkip>();

        // 排序要有确定性：ISK/h 相同的时候按 id 排，否则同一个界面上两次刷新顺序会变，
        // 用户会以为自己看错了。
        var ordered = candidates
            .OrderByDescending(candidate => candidate.IskPerHour)
            .ThenBy(candidate => candidate.PlanId)
            .ToList();

        foreach (var candidate in ordered)
        {
            var line = LineOf(candidate.Activity);
            if (line is null)
            {
                skipped.Add(new LauncherSkip(
                    candidate,
                    string.IsNullOrWhiteSpace(candidate.Activity)
                        ? "计划没有活动类型"
                        : $"不认识的活动类型「{candidate.Activity}」"));
                continue;
            }

            // 先看自己的角色，再退而求其次找别人空着的同类产线。
            var target = FindFree(remaining, candidate.Character, line)
                ?? FindAnyFree(remaining, line);

            if (target is null)
            {
                skipped.Add(new LauncherSkip(
                    candidate,
                    $"{CapacityLine.Label(line)}产线已满"));
                continue;
            }

            remaining[target.Value] -= 1;
            assignments.Add(new LauncherAssignment(
                candidate.PlanId,
                candidate.Name,
                target.Value.Character,
                line,
                candidate.IskPerHour));
        }

        return new LauncherResult(assignments, skipped);
    }

    private static (string Character, string Line)? FindFree(
        Dictionary<(string Character, string Line), int> remaining,
        string? character,
        string line)
    {
        if (string.IsNullOrWhiteSpace(character))
        {
            return null;
        }

        foreach (var key in remaining.Keys)
        {
            if (key.Line == line
                && string.Equals(key.Character, character, StringComparison.Ordinal)
                && remaining[key] > 0)
            {
                return key;
            }
        }

        return null;
    }

    private static (string Character, string Line)? FindAnyFree(
        Dictionary<(string Character, string Line), int> remaining,
        string line)
    {
        foreach (var key in remaining.Keys.OrderBy(k => k.Character, StringComparer.Ordinal))
        {
            if (key.Line == line && remaining[key] > 0)
            {
                return key;
            }
        }

        return null;
    }
}
