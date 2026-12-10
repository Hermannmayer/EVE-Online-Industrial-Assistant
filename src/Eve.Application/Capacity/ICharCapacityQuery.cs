namespace Eve.Application.Capacity;

/// <summary>How many lines of one type a character is using, and how many they have.</summary>
/// <param name="Line">Line type: manufacturing, research or reaction.</param>
/// <param name="Used">Lines occupied by plans.</param>
/// <param name="Max">Lines available from skills.</param>
public sealed record CharLineUsage(string Line, int Used, int Max)
{
    /// <summary>Whether the character has more plans queued than lines.</summary>
    /// <remarks>
    /// Allowed and common: plans can be queued before the lines free up. The panel shows it
    /// in a warning colour rather than refusing the plan.
    /// </remarks>
    public bool IsOverCapacity => Used > Max;
}

/// <summary>Line usage for one character.</summary>
/// <param name="CharacterName">Character name; empty for unassigned plans.</param>
/// <param name="Lines">One entry per line type, in display order.</param>
/// <param name="ReadyCount">Plans finished but not yet delivered.</param>
public sealed record CharCapacityRow(
    string CharacterName,
    IReadOnlyList<CharLineUsage> Lines,
    int ReadyCount);

/// <summary>Industry line capacity per character.</summary>
/// <remarks>
/// Two counting conventions, both from v1 and both needed:
/// the dashboard counts only jobs actually running, while the industry page's occupancy
/// panel also counts plans still queued and plans waiting to be delivered. Mixing them up
/// makes either number disagree with the other screen.
/// </remarks>
public interface ICharCapacityQuery
{
    /// <summary>Line usage for every known character.</summary>
    /// <param name="includePlanned">
    /// True counts queued and awaiting-delivery plans; false counts only running jobs.
    /// </param>
    /// <returns>One row per character, including characters with nothing queued.</returns>
    IReadOnlyList<CharCapacityRow> ListAll(bool includePlanned = true);
}