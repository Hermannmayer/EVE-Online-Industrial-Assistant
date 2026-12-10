namespace Eve.Application.Icons;

/// <summary>Local cache of EVE type icons.</summary>
/// <remarks>
/// <para>
/// v1 downloads every icon up front in <c>geticon.py</c>. v2 fetches on demand: the app
/// shows a few dozen rows at a time, and a first-run bulk download of tens of thousands of
/// images is a lot of waiting for something the user may never scroll to.
/// </para>
/// <para>
/// Icons are cosmetic, so every failure here is silent by design -- a missing icon must
/// never break a page or raise a dialog.
/// </para>
/// </remarks>
/// <summary>Which image variant to fetch.</summary>
/// <remarks>
/// The image server serves a different picture per variant, and using the wrong one is
/// silent: a blueprint asked for as <c>icon</c> returns the product's picture, which looks
/// plausible and is simply wrong.
/// </remarks>
public enum IconKind
{
    /// <summary>Normal item icon (<c>/icon</c>).</summary>
    Item,

    /// <summary>Blueprint icon (<c>/bp</c>).</summary>
    Blueprint,
}

public interface IIconCacheService
{
    /// <summary>Get the cached PNG for a type, downloading it when absent.</summary>
    /// <param name="typeId">EVE type id.</param>
    /// <param name="cancellationToken">Cancellation token.</param>
    /// <returns>Absolute path to the PNG, or null when the type has no icon.</returns>
    /// <remarks>
    /// Returns null rather than throwing for types without an icon, and remembers that
    /// answer on disk: without a negative marker, every scroll back over such a row would
    /// issue another HTTP request.
    /// </remarks>
    Task<string?> GetIconPathAsync(
        int typeId,
        IconKind kind = IconKind.Item,
        CancellationToken cancellationToken = default);
}