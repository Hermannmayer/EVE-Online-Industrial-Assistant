using Eve.Domain.Inventory;

namespace Eve.Application.Commands;

/// <summary>Outcome of importing an inventory clipboard paste.</summary>
/// <param name="Added">Rows written.</param>
/// <param name="Updated">Rows whose quantity was replaced.</param>
/// <param name="Unresolved">Item names that matched nothing.</param>
/// <param name="Parsed">Entries the parser recognised.</param>
/// <param name="Message">User-facing summary.</param>
public sealed record InventoryImportResult(
    int Added,
    int Updated,
    IReadOnlyList<string> Unresolved,
    int Parsed,
    string Message);

/// <summary>Imports the in-game inventory clipboard into a hangar.</summary>
/// <remarks>
/// <para>
/// The game copies the hangar as tab-separated lines of name + quantity (plus volume and
/// price columns, which the parser drops). The parsing itself is
/// <see cref="ClipboardImport.Parse"/>; this type only resolves names and writes.
/// </para>
/// <para>
/// **Unresolved names are reported, not silently dropped.** An item the database does not
/// know about is either a brand-new SDE type or a mistyped paste; in both cases the user
/// has to see it, because a silently short import looks like a successful one.
/// </para>
/// </remarks>
public interface IInventoryImportService
{
    /// <summary>Import pasted clipboard text into a hangar.</summary>
    /// <param name="hangarId">Target hangar.</param>
    /// <param name="raw">Clipboard text.</param>
    /// <param name="incremental">True adds to what is stored; false replaces the quantity.</param>
    /// <returns>Counts and the list of names that could not be resolved.</returns>
    /// <remarks>Side effect: writes user.inventory_items.</remarks>
    InventoryImportResult Import(long hangarId, string? raw, bool incremental = true);
}