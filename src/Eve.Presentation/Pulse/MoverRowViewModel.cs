using System.Globalization;
using Eve.Application.Queries;

namespace Eve.Presentation.Pulse;

/// <summary>One row of the movers board.</summary>
/// <param name="source">Source row.</param>
public sealed class MoverRowViewModel(MoverRow source) : ViewModelBase
{
    /// <summary>Item name.</summary>
    public string Name => source.Name;

    /// <summary>Window price.</summary>
    public string PriceText => source.Price.ToString("N2", CultureInfo.InvariantCulture);

    /// <summary>Signed change percent.</summary>
    public string ChangeText => source.ChangePercent.ToString("+0.0;-0.0;0.0", CultureInfo.InvariantCulture) + "%";

    /// <summary>Numeric change, for colouring by direction.</summary>
    public double ChangeValue => source.ChangePercent;

    /// <summary>Average daily volume.</summary>
    public string VolumeText => source.Volume.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Volume relative to the 30-day average, or a dash.</summary>
    public string RatioText => source.VolumeRatio is null
        ? "—"
        : source.VolumeRatio.Value.ToString("0.0", CultureInfo.InvariantCulture) + "x";

    /// <summary>Whether the move is large enough to flag.
    /// <remarks>
    /// Flagged rather than hidden: a 200%+ move is either a real event or a data
    /// problem, and the user is better placed to judge than an automatic filter.
    /// </remarks>
    public bool Extreme => source.Extreme;

    /// <summary>Marker shown next to extreme rows.</summary>
    public string ExtremeText => source.Extreme ? "极端" : string.Empty;
}