using System.Net;
using Eve.Application.Icons;

namespace Eve.Infrastructure.Icons;

/// <summary>Downloads and caches EVE type icons on disk.</summary>
/// <remarks>
/// <para>
/// Cache layout matches v1 (<c>caches/icons/{type_id}.png</c>) so an existing v1 folder can
/// simply be copied over.
/// </para>
/// <para>
/// A missing icon is recorded as an empty <c>{type_id}.missing</c> marker. Without it, a
/// type the image server does not know would be re-requested every time its row scrolled
/// back into view -- slow, and rude to a free service.
/// </para>
/// </remarks>
public sealed class IconCacheService : IIconCacheService
{
    /// <summary>Image endpoint, same one v1 uses.</summary>
    private const string BaseUrl = "https://images.evetech.net/types";

    /// <summary>Pixel size to request.</summary>
    /// <remarks>64 matches v1 and the 50px table column; larger only wastes bandwidth.</remarks>
    private const int IconSize = 64;

    private readonly AppPaths _paths;
    private readonly HttpClient _http;

    /// <summary>Guards against two rows of the same type downloading at once.</summary>
    private readonly Dictionary<int, Task<string?>> _inFlight = [];
    private readonly Lock _gate = new();

    /// <summary>Create the service.</summary>
    /// <param name="paths">Data paths.</param>
    /// <param name="http">HTTP client.</param>
    public IconCacheService(AppPaths paths, HttpClient http)
    {
        ArgumentNullException.ThrowIfNull(paths);
        ArgumentNullException.ThrowIfNull(http);

        _paths = paths;
        _http = http;
    }

    /// <inheritdoc />
    public Task<string?> GetIconPathAsync(
        int typeId,
        IconKind kind = IconKind.Item,
        CancellationToken cancellationToken = default)
    {
        if (typeId <= 0)
        {
            return Task.FromResult<string?>(null);
        }

        // The variant is part of the file name: the same type id yields a different picture
        // for item and blueprint, and sharing one cache file would show the wrong one.
        var suffix = kind == IconKind.Blueprint ? ".bp" : string.Empty;
        var iconPath = Path.Combine(_paths.IconsDirectory, $"{typeId}{suffix}.png");
        if (File.Exists(iconPath))
        {
            return Task.FromResult<string?>(iconPath);
        }

        var missingPath = Path.Combine(_paths.IconsDirectory, $"{typeId}{suffix}.missing");
        if (File.Exists(missingPath))
        {
            return Task.FromResult<string?>(null);
        }

        lock (_gate)
        {
            if (_inFlight.TryGetValue(typeId, out var running))
            {
                return running;
            }

            var task = DownloadAsync(typeId, kind, iconPath, missingPath, cancellationToken);
            _inFlight[typeId] = task;
            _ = task.ContinueWith(
                _ => { lock (_gate) { _inFlight.Remove(typeId); } },
                TaskScheduler.Default);

            return task;
        }
    }

    private async Task<string?> DownloadAsync(
        int typeId,
        IconKind kind,
        string iconPath,
        string missingPath,
        CancellationToken cancellationToken)
    {
        try
        {
            Directory.CreateDirectory(_paths.IconsDirectory);

            var variant = kind == IconKind.Blueprint ? "bp" : "icon";
            var url = $"{BaseUrl}/{typeId}/{variant}?size={IconSize}";
            using var response = await _http
                .GetAsync(url, cancellationToken)
                .ConfigureAwait(false);

            if (response.StatusCode == HttpStatusCode.NotFound)
            {
                await File.WriteAllTextAsync(missingPath, string.Empty, cancellationToken).ConfigureAwait(false);
                return null;
            }

            if (!response.IsSuccessStatusCode)
            {
                // Transient (5xx, rate limit): no marker, so a later attempt can succeed.
                return null;
            }

            var bytes = await response.Content.ReadAsByteArrayAsync(cancellationToken).ConfigureAwait(false);
            if (bytes.Length == 0)
            {
                return null;
            }

            // Write via a temp file: a partially written PNG is worse than none, because the
            // decoder then fails on a file the cache believes is complete.
            var tempPath = iconPath + ".part";
            await File.WriteAllBytesAsync(tempPath, bytes, cancellationToken).ConfigureAwait(false);
            File.Move(tempPath, iconPath, overwrite: true);

            return iconPath;
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or IOException)
        {
            // Icons are cosmetic; never let this surface.
            return null;
        }
    }
}