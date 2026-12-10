using System.Globalization;
using Eve.Application.Capacity;
using Eve.Domain.Capacity;

namespace Eve.Presentation.Items;

/// <summary>One character's industry line usage, ready for the dashboard panel.</summary>
/// <remarks>
/// The panel exists to answer "who has spare lines", so a character with nothing queued
/// still gets a row showing full availability rather than being hidden.
/// </remarks>
public sealed class CharCapacityRowViewModel(CharCapacityRow source) : ViewModelBase
{
    /// <summary>Character name.</summary>
    public string CharacterName => string.IsNullOrWhiteSpace(source.CharacterName)
        ? "（未分配）"
        : source.CharacterName;

    /// <summary>Manufacturing usage as "used/max".</summary>
    public string ManufacturingText => Text(CapacityLine.Manufacturing);

    /// <summary>Research usage as "used/max".</summary>
    public string ResearchText => Text(CapacityLine.Research);

    /// <summary>Reaction usage as "used/max".</summary>
    public string ReactionText => Text(CapacityLine.Reaction);

    /// <summary>Fill fraction for the manufacturing bar, 0-100.</summary>
    public double ManufacturingPercent => Percent(CapacityLine.Manufacturing);

    /// <summary>Fill fraction for the research bar, 0-100.</summary>
    public double ResearchPercent => Percent(CapacityLine.Research);

    /// <summary>Fill fraction for the reaction bar, 0-100.</summary>
    public double ReactionPercent => Percent(CapacityLine.Reaction);

    /// <summary>Whether any line type is over capacity.</summary>
    /// <remarks>
    /// Queueing more plans than you have lines is allowed and common; the panel warns
    /// rather than refusing, because the user may be planning days ahead.
    /// </remarks>
    public bool IsOverCapacity => source.Lines.Any(line => line.IsOverCapacity);

    /// <summary>Awaiting-delivery hint; empty when nothing is waiting.</summary>
    public string ReadyText => source.ReadyCount > 0
        ? "待下线 " + source.ReadyCount.ToString(CultureInfo.InvariantCulture)
        : string.Empty;

    /// <summary>Whether there are plans waiting to be delivered.</summary>
    public bool HasReady => source.ReadyCount > 0;

    private CharLineUsage? Line(string line)
        => source.Lines.FirstOrDefault(entry => string.Equals(entry.Line, line, StringComparison.Ordinal));

    private string Text(string line)
    {
        var usage = Line(line);
        return usage is null
            ? "—"
            : usage.Used.ToString(CultureInfo.InvariantCulture)
              + "/"
              + usage.Max.ToString(CultureInfo.InvariantCulture);
    }

    private double Percent(string line)
    {
        var usage = Line(line);
        if (usage is null || usage.Max <= 0)
        {
            return 0;
        }

        // 超产能时进度条封顶 100%，否则会很早撑满布局；占用数字本身仍然显示真实值。
        return Math.Clamp(usage.Used * 100.0 / usage.Max, 0, 100);
    }
}