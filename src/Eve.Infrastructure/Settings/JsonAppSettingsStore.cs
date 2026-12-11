using System.Text.Json;
using Eve.Application.Settings;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Settings;

/// <summary>把应用设置存成 JSON（<c>settings.json</c>，与四个库同目录）。</summary>
/// <remarks>
/// 读写策略与 <see cref="JsonTableLayoutStore"/> 一致：原子写、读坏文件当默认值、写失败静默。
/// 配置坏了不该让程序打不开 —— 这是同一个原则的第二次应用。
/// </remarks>
public sealed class JsonAppSettingsStore : IAppSettingsStore
{
    private const string FileName = "settings.json";

    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        WriteIndented = true,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
    };

    private readonly string _path;
    private readonly object _gate = new();

    /// <inheritdoc />
    public event Action<AppSettings>? SettingsChanged;

    /// <summary>创建存储。</summary>
    /// <param name="paths">数据目录解析器。</param>
    public JsonAppSettingsStore(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);

        var directory = Path.GetDirectoryName(paths.User);
        _path = string.IsNullOrEmpty(directory) ? FileName : Path.Combine(directory, FileName);
    }

    /// <inheritdoc />
    public AppSettings Load()
    {
        lock (_gate)
        {
            if (!File.Exists(_path))
            {
                return AppSettings.Empty;
            }

            try
            {
                using var stream = File.OpenRead(_path);
                return JsonSerializer.Deserialize<AppSettings>(stream, SerializerOptions)
                    ?? AppSettings.Empty;
            }
            catch (JsonException)
            {
                return AppSettings.Empty;
            }
            catch (IOException)
            {
                return AppSettings.Empty;
            }
            catch (UnauthorizedAccessException)
            {
                return AppSettings.Empty;
            }
        }
    }

    /// <inheritdoc />
    public void Save(AppSettings settings)
    {
        ArgumentNullException.ThrowIfNull(settings);

        var saved = false;
        lock (_gate)
        {
            var temporary = _path + ".tmp";
            try
            {
                using (var stream = File.Create(temporary))
                {
                    JsonSerializer.Serialize(stream, settings, SerializerOptions);
                }

                File.Move(temporary, _path, overwrite: true);
                saved = true;
            }
            catch (IOException)
            {
                // 存不下不抛：配置丢失不该打断用户当前操作。
            }
            catch (UnauthorizedAccessException)
            {
            }
            finally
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
            }
        }

        if (saved)
        {
            SettingsChanged?.Invoke(settings);
        }
    }

    /// <inheritdoc />
    public Task SaveAsync(AppSettings settings, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        Save(settings);
        return Task.CompletedTask;
    }
}
