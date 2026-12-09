using Eve.Application.Commands;
using Eve.Application.Queries;
using Eve.Domain.Inventory;

namespace Eve.Infrastructure.Commands;

/// <summary>Inventory clipboard import (SQLite).</summary>
/// <remarks>Resolves names, then delegates every write to <see cref="IInventoryCommand"/>.</remarks>
public sealed class SqliteInventoryImportService : IInventoryImportService
 {
    private readonly IItemQuery _items;
    private readonly IInventoryCommand _command;

    /// <summary>Create the service.</summary>
    /// <param name="items">Item lookup.</param>
    /// <param name="command">Inventory writer.</param>
    public SqliteInventoryImportService(IItemQuery items, IInventoryCommand command)
    {
        ArgumentNullException.ThrowIfNull(items);
        ArgumentNullException.ThrowIfNull(command);
        _items = items;
        _command = command;
    }

    /// <inheritdoc />
    public InventoryImportResult Import(long hangarId, string? raw, bool incremental = true)
    {
        var parsed = ClipboardImport.MergeSameName(ClipboardImport.Parse(raw));
        if (parsed.Count == 0)
        {
            return new InventoryImportResult(0, 0, [], 0, "剪贴板里没有识别到物品。");
        }

        var added = 0;
        var updated = 0;
        var unresolved = new List<string>();

        foreach (var entry in parsed)
        {
            var typeId = Resolve(entry.Name);
            if (typeId is null)
            {
                // Reported rather than skipped: a short import that looks successful is worse
                // than one that names what it could not place.
                unresolved.Add(entry.Name);
                continue;
            }

            var result = incremental
                ? Add(hangarId, typeId.Value, entry.Quantity)
                : Set(hangarId, typeId.Value, entry.Quantity);

            if (result)
            {
                if (incremental)
                {
                    added++;
                }
                else
                {
                    updated++;
                }
            }
        }

        var message = incremental
            ? $"增量导入 {added} 项"
            : $"全量设置 {updated} 项";
        if (unresolved.Count > 0)
        {
            message += $"；{unresolved.Count} 项未能识别";
        }

        return new InventoryImportResult(added, updated, unresolved, parsed.Count, message);
    }

    private bool Add(long hangarId, int typeId, long quantity)
    {
        // Incremental import must never zero an existing stack: a paste of 0 means the item
        // was not there, not that the stored count should be cleared.
        if (quantity <= 0)
        {
            return false;
        }

        return _command.AddItem(hangarId, typeId, quantity).Ok;
    }

    private bool Set(long hangarId, int typeId, long quantity)
        => _command.SetQuantity(hangarId, typeId, quantity).Ok;

    /// <summary>Exact-name lookup; null when nothing matches unambiguously.</summary>
    /// <param name="name">Item name from the paste.</param>
    /// <returns>Type id, or null.</returns>
    /// <remarks>
    /// Only an exact (case-insensitive) name is accepted. The paste carries the full in-game
    /// name, and a fuzzy match would silently place the wrong item -- a quantity landing on
    /// the wrong row is far harder to notice than an entry reported as unresolved.
    /// </remarks>
    private int? Resolve(string name)
    {
        var candidates = _items.SearchByName(name, 20);
        foreach (var candidate in candidates)
        {
            if (string.Equals(candidate.ZhName, name, StringComparison.OrdinalIgnoreCase)
                || string.Equals(candidate.EnName, name, StringComparison.OrdinalIgnoreCase))
            {
                return candidate.TypeId;
            }
        }

        return null;
    }
}