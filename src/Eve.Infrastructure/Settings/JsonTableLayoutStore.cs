using System.Text.Json;
using System.Text.Json.Serialization;
using Eve.Application.Settings;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Settings;

/// <summary>把表格布局存成一个 JSON 文件（<c>table-layouts.json</c>，与四个库同目录）。</summary>
/// <remarks>
/// <para>
/// 设计取舍：
/// </para>
/// <list type="bullet">
/// <item><description>**原子写**：先写 <c>.tmp</c> 再替换，避免写到一半断电留下半个 JSON。</description></item>
/// <item><description>**读到坏文件不崩**：解析失败当作「没保存过」，让用户还能用默认布局打开页面。</description></item>
/// <item><description>**写失败不抛给 UI**：布局存不下是小事，不该让页面打不开。</description></item>
/// </list>
/// <para>
/// 文件位置跟随数据目录：便携版就在 exe 旁，安装版在 LocalAppData —— 与四个库一致，
/// 用户搬走整个目录时布局跟着走。
/// </para>
/// </remarks>
public sealed class JsonTableLayoutStore : ITableLayoutStore
{
    private const string FileName = "table-layouts.json";

    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        WriteIndented = true,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    private readonly string _path;
    private readonly object _gate = new();

    /// <summary>创建存储。</summary>
    /// <param name="paths">数据目录解析器，用于定位设置文件。</param>
    /// <remarks>设置文件放在 user.db 同目录：与四个库一致，用户搬走整个目录时布局跟着走。</remarks>
    public JsonTableLayoutStore(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);

        // 用 user.db 所在目录（那是唯一可写的库，设置写它旁边最自然）。
        var directory = Path.GetDirectoryName(paths.User);
        _path = string.IsNullOrEmpty(directory)
            ? FileName
            : Path.Combine(directory, FileName);
    }

    /// <inheritdoc />
    public TableLayoutSnapshot? Load(string tableName)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(tableName);

        lock (_gate)
        {
            var all = ReadAll();
            return all.TryGetValue(tableName, out var layout) ? layout : null;
        }
    }

    /// <inheritdoc />
    public void Save(string tableName, TableLayoutSnapshot layout)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(tableName);
        ArgumentNullException.ThrowIfNull(layout);

        lock (_gate)
        {
            var all = ReadAll();
            all[tableName] = layout;
            WriteAll(all);
        }
    }

    /// <summary>读整份文件；不存在或损坏都返回空表。</summary>
    private Dictionary<string, TableLayoutSnapshot> ReadAll()
    {
        if (!File.Exists(_path))
        {
            return new Dictionary<string, TableLayoutSnapshot>(StringComparer.Ordinal);
        }

        try
        {
            using var stream = File.OpenRead(_path);
            var loaded = JsonSerializer.Deserialize<Dictionary<string, TableLayoutSnapshot>>(
                stream, SerializerOptions);

            return loaded is null
                ? new Dictionary<string, TableLayoutSnapshot>(StringComparer.Ordinal)
                : new Dictionary<string, TableLayoutSnapshot>(loaded, StringComparer.Ordinal);
        }
        catch (JsonException)
        {
            // 文件被手改坏或旧版本格式不符：当作没保存过，用户拿默认布局。
            return new Dictionary<string, TableLayoutSnapshot>(StringComparer.Ordinal);
        }
        catch (IOException)
        {
            // 文件被别的进程占着：同上，不让读失败挡住页面。
            return new Dictionary<string, TableLayoutSnapshot>(StringComparer.Ordinal);
        }
        catch (UnauthorizedAccessException)
        {
            return new Dictionary<string, TableLayoutSnapshot>(StringComparer.Ordinal);
        }
    }

    /// <summary>整份写回；先写临时文件再替换，失败静默。</summary>
    private void WriteAll(Dictionary<string, TableLayoutSnapshot> all)
    {
        var temporary = _path + ".tmp";

        try
        {
            using (var stream = File.Create(temporary))
            {
                JsonSerializer.Serialize(stream, all, SerializerOptions);
            }

            File.Move(temporary, _path, overwrite: true);
        }
        catch (IOException)
        {
            // 存不下就算了：布局丢失不影响数据正确性，不该把异常抛给 UI。
        }
        catch (UnauthorizedAccessException)
        {
        }
        finally
        {
            TryDeleteTemporary(temporary);
        }
    }

    private static void TryDeleteTemporary(string temporary)
    {
        try
        {
            if (File.Exists(temporary))
            {
                File.Delete(temporary);
            }
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }
}
