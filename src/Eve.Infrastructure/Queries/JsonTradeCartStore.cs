using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Queries;

namespace Eve.Infrastructure.Queries;

/// <summary>Trade cart store backed by a JSON file (same shape as v1 data/trade_cart.json).</summary>
/// <remarks>
/// The file format is kept byte-compatible with v1 so an existing cart keeps working
/// after the switch: <c>{ version: 1, items: [...] }</c> with the same field names.
/// </remarks>
public sealed class JsonTradeCartStore : ITradeCartStore
{
    private static readonly JsonSerializerOptions WriteOptions = new()
    {
        WriteIndented = true,
    };

    private readonly string _path;

    /// <summary>Create the store.</summary>
    /// <param name="path">Path to trade_cart.json.</param>
    public JsonTradeCartStore(string path) => _path = path;

    /// <inheritdoc />
    public IReadOnlyList<CartGroup> Load()
    {
        var items = ReadItems();
        if (items.Count == 0)
        {
            return [];
        }

        return items
            .GroupBy(GroupKeyOf)
            .Select(g => new CartGroup(g.Key, LabelOf(g.First()), g.Select(ToLine).ToList()))
            .ToList();
    }

    /// <inheritdoc />
    public bool SetQuantity(int typeId, string groupKey, int quantity)
        => Mutate(item =>
        {
            item["qty"] = Math.Max(1, quantity);
            return true;
        }, typeId, groupKey);

    /// <inheritdoc />
    public bool TogglePurchased(int typeId, string groupKey)
        => Mutate(item =>
        {
            item["purchased"] = !(item["purchased"]?.GetValue<bool>() ?? false);
            return true;
        }, typeId, groupKey);

    /// <inheritdoc />
    public bool Remove(int typeId, string groupKey)
    {
        var (root, items) = ReadDocument();
        var removed = items.RemoveAll(item =>
            TypeIdOf(item) == typeId && GroupKeyOf(item) == groupKey);
        if (removed == 0)
        {
            return false;
        }

        WriteDocument(root, items);
        return true;
    }

    /// <inheritdoc />
    public int ClearPurchased()
    {
        var (root, items) = ReadDocument();
        var removed = items.RemoveAll(item => item["purchased"]?.GetValue<bool>() ?? false);
        if (removed > 0)
        {
            WriteDocument(root, items);
        }

        return removed;
    }

    private bool Mutate(Func<JsonObject, bool> change, int typeId, string groupKey)
    {
        var (root, items) = ReadDocument();
        var target = items.FirstOrDefault(item =>
            TypeIdOf(item) == typeId && GroupKeyOf(item) == groupKey);
        if (target is null)
        {
            return false;
        }

        change(target);
        WriteDocument(root, items);
        return true;
    }

    private (JsonObject Root, List<JsonObject> Items) ReadDocument()
    {
        var root = new JsonObject { ["version"] = 1 };
        try
        {
            if (File.Exists(_path))
            {
                var text = File.ReadAllText(_path);
                if (!string.IsNullOrWhiteSpace(text) && JsonNode.Parse(text) is JsonObject parsed)
                {
                    root = parsed;
                }
            }
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            // A damaged scratch pad must not crash the page: start from an empty cart.
            root = new JsonObject { ["version"] = 1 };
        }

        var items = new List<JsonObject>();
        if (root["items"] is JsonArray array)
        {
            foreach (var node in array)
            {
                if (node is JsonObject item)
                {
                    items.Add(item);
                }
            }
        }

        return (root, items);
    }

    private void WriteDocument(JsonObject root, List<JsonObject> items)
    {
        var array = new JsonArray();
        foreach (var item in items)
        {
            array.Add(item.DeepClone());
        }

        root["items"] = array;
        root["version"] = 1;

        var directory = Path.GetDirectoryName(_path);
        if (!string.IsNullOrEmpty(directory))
        {
            Directory.CreateDirectory(directory);
        }

        // Write to a temp file then move: an interrupted write would otherwise leave a
        // truncated cart, which Load treats as empty -- silently losing every line.
        var temp = _path + ".tmp";
        File.WriteAllText(temp, root.ToJsonString(WriteOptions));
        File.Move(temp, _path, overwrite: true);
    }

    private List<JsonObject> ReadItems() => ReadDocument().Items;

    private static int TypeIdOf(JsonObject item)
        => item["type_id"]?.GetValue<int>() ?? 0;

    private static string GroupKeyOf(JsonObject item) => string.Join(
        "|",
        Text(item, "from_hub"),
        Text(item, "from_mode"),
        Text(item, "to_hub"),
        Text(item, "to_mode"));

    private static string LabelOf(JsonObject item)
    {
        var from = Text(item, "from_hub");
        var to = Text(item, "to_hub");
        var fromMode = Text(item, "from_mode") is "buy" ? "买单" : "卖单";
        var toMode = Text(item, "to_mode") is "buy" ? "买单" : "卖单";
        return $"{from}({fromMode}) → {to}({toMode})";
    }

    private static string Text(JsonObject item, string key)
        => item[key]?.GetValue<string>() ?? string.Empty;

    private static double Number(JsonObject item, string key)
        => item[key]?.GetValue<double>() ?? 0;

    private static CartLine ToLine(JsonObject item)
    {
        var typeId = TypeIdOf(item);
        var name = Text(item, "zh");
        if (string.IsNullOrWhiteSpace(name))
        {
            name = Text(item, "en");
        }

        if (string.IsNullOrWhiteSpace(name))
        {
            name = typeId.ToString(CultureInfo.InvariantCulture);
        }

        return new CartLine(
            typeId,
            name,
            Text(item, "from_hub"),
            Text(item, "from_mode"),
            Text(item, "to_hub"),
            Text(item, "to_mode"),
            Number(item, "price_a"),
            Number(item, "price_b"),
            Number(item, "spread"),
            Number(item, "volume"),
            item["qty"]?.GetValue<int>() ?? 0,
            item["purchased"]?.GetValue<bool>() ?? false);
    }
}