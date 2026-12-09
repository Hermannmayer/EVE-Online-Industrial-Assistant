namespace Eve.Application.Orders;

/// <summary>Outcome of importing an order export file.</summary>
/// <param name="Ok">Whether the import ran.</param>
/// <param name="Code">Machine-readable outcome code.</param>
/// <param name="Message">User-facing explanation.</param>
/// <param name="Imported">Orders written.</param>
/// <param name="Skipped">Lines that could not be parsed.</param>
/// <param name="Changes">Detected fills/cancellations.</param>
public sealed record OrderImportResult(
    bool Ok,
    string Code,
    string Message,
    int Imported = 0,
    int Skipped = 0,
    IReadOnlyList<Eve.Domain.Orders.OrderChange>? Changes = null);

/// <summary>Imports order export files into open_orders.</summary>
/// <remarks>
/// <para>
/// Ported from v1's <c>readOrders</c>. The parsing and classification live in
/// <see cref="Eve.Domain.Orders.OrderExportParser"/> and
/// <see cref="Eve.Domain.Orders.OrderChangeClassifier"/>; this type handles the file
/// and the database.
/// </para>
/// <para>
/// **An export older than the last ESI sync is refused.** ESI is the authoritative
/// source; letting an older file replace newer data would make the wallet logic think
/// live orders were filled, and it would then move the user's money for trades that
/// never happened.
/// </para>
/// <para>
/// **Changes are only compared inside the ownership groups this file covers.** An export
/// contains one character's personal orders or one corporation's orders; diffing against
/// the whole table would mark other groups' orders as filled.
/// </para>
/// </remarks>
public interface IOrderImportService
{
    /// <summary>The directory the game writes exports to.</summary>
    /// <remarks>
    /// Fixed to the game's default path rather than configurable: v1 removed the custom
    /// directory input at the user's request.
    /// </remarks>
    string DefaultExportDirectory { get; }

    /// <summary>Import the newest export file found in the default directory.</summary>
    /// <param name="cancellationToken">Cancellation.</param>
    /// <returns>Outcome; never throws for a missing file.</returns>
    /// <remarks>Writes to user.open_orders.</remarks>
    Task<OrderImportResult> ImportLatestAsync(CancellationToken cancellationToken = default);

    /// <summary>Import one specific file.</summary>
    /// <param name="path">Path to the export file.</param>
    /// <param name="cancellationToken">Cancellation.</param>
    /// <returns>Outcome.</returns>
    /// <remarks>Writes to user.open_orders.</remarks>
    Task<OrderImportResult> ImportFileAsync(string path, CancellationToken cancellationToken = default);
}