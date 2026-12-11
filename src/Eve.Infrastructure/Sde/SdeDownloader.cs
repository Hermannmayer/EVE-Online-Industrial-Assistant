using System.IO.Compression;
using System.Net;
using System.Net.Http.Headers;
using System.Text.Json;
using Eve.Domain.Sde;

namespace Eve.Infrastructure.Sde;

/// <summary>SDE 的下载与解压。</summary>
/// <remarks>
/// <para>三条防护，每条对应一类会让人白等半天的失败：</para>
/// <list type="number">
/// <item><description>**先下到 .part 再改名**：112 MB 下载中断后，半截的 sde.zip
/// 会被当成完整文件，解压时抛一个莫名其妙的「central directory not found」。</description></item>
/// <item><description>**Range 续传**：112 MB 断一次要从头开始，慢网络上几乎等于永远下不完。</description></item>
/// <item><description>**解压完成标记最后写**：只按「目录存在」判定会让提取到一半的残留
/// 被当成完整缓存，后续导入缺物品数据，表现为「数据不全」而不是明确失败。</description></item>
/// </list>
/// </remarks>
public sealed class SdeDownloader : ISdeDownloader, IDisposable
{
    /// <summary>CCP 官方 SDE 导出地址。</summary>
    public const string ZipUrl =
        "https://eve-static-data-export.s3-eu-west-1.amazonaws.com/tranquility/sde.zip";

    private const string MarkerFileName = "_extracted.json";

    private readonly HttpClient _http;
    private readonly string _root;
    private readonly bool _ownsHttpClient;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly object _subLock = new();
    private readonly List<IProgress<double>> _subscribers = [];
    private long _lastReportTicks;
    private double _lastReportedValue = -1;

    /// <summary>创建下载器。</summary>
    /// <param name="http">HTTP 客户端（需要较长超时，112 MB）。</param>
    /// <param name="root">SDE 缓存根目录，通常放在数据目录下的 sde/。</param>
    /// <param name="ownsHttpClient">是否在释放时一并释放 <paramref name="http"/>。</param>
    public SdeDownloader(HttpClient http, string root, bool ownsHttpClient = false)
    {
        ArgumentNullException.ThrowIfNull(http);
        ArgumentException.ThrowIfNullOrWhiteSpace(root);
        _http = http;
        _root = root;
        _ownsHttpClient = ownsHttpClient;
    }

    private string ZipPath => Path.Combine(_root, "sde.zip");

    private string PartPath => ZipPath + ".part";

    private string ExtractDir => Path.Combine(_root, "extracted");

    private string MarkerPath => Path.Combine(ExtractDir, MarkerFileName);

    /// <inheritdoc />
    public Task<SdeStatus> GetStatusAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();

        var zipExists = File.Exists(ZipPath);
        var zipBytes = zipExists ? new FileInfo(ZipPath).Length : 0;

        // 标记文件存在才算解压完成 —— 目录存在可能只是解到一半。
        if (File.Exists(MarkerPath))
        {
            try
            {
                using var stream = File.OpenRead(MarkerPath);
                var marker = JsonSerializer.Deserialize<Marker>(stream);
                return Task.FromResult(new SdeStatus(
                    true, ZipPath, zipBytes, marker?.ExtractedAt, Reason: null));
            }
            catch (JsonException)
            {
                // 标记坏了当作没解压：宁可重来一次，也不要读半份数据。
            }
            catch (IOException)
            {
            }
        }

        var reason = zipExists ? "已下载但未解压" : "尚未下载（约 112 MB）";
        return Task.FromResult(new SdeStatus(false, ZipPath, zipBytes, null, reason));
    }

    /// <inheritdoc />
    public async Task<string> EnsureAsync(
        IProgress<double>? progress = null,
        CancellationToken cancellationToken = default)
    {
        if (progress is not null)
        {
            lock (_subLock)
            {
                _subscribers.Add(progress);
            }
        }

        try
        {
            await _gate.WaitAsync(cancellationToken).ConfigureAwait(false);
            try
            {
                var status = await GetStatusAsync(cancellationToken).ConfigureAwait(false);
                if (status.IsReady)
                {
                    BroadcastProgress(1.0, force: true);
                    return ExtractDir;
                }

                Directory.CreateDirectory(_root);

                if (!File.Exists(ZipPath))
                {
                    await DownloadAsync(cancellationToken).ConfigureAwait(false);
                }

                Extract();
                return ExtractDir;
            }
            finally
            {
                _gate.Release();
            }
        }
        finally
        {
            if (progress is not null)
            {
                lock (_subLock)
                {
                    _subscribers.Remove(progress);
                }
            }
        }
    }

    /// <summary>下载到 .part，完成后才改名为正式文件。</summary>
    private async Task DownloadAsync(CancellationToken cancellationToken)
    {
        var resumeFrom = File.Exists(PartPath) ? new FileInfo(PartPath).Length : 0;

        using var request = new HttpRequestMessage(HttpMethod.Get, ZipUrl);

        // 有半截就续传：112 MB 重下一遍在慢网络上几乎等于永远下不完。
        if (resumeFrom > 0)
        {
            request.Headers.Range = new RangeHeaderValue(resumeFrom, null);
        }

        using var response = await _http
            .SendAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken)
            .ConfigureAwait(false);

        // 服务器不认 Range（返回 200 而非 206）时从头写，否则会把整份接在半截后面。
        if (resumeFrom > 0 && response.StatusCode != HttpStatusCode.PartialContent)
        {
            resumeFrom = 0;
        }

        response.EnsureSuccessStatusCode();

        var total = response.Content.Headers.ContentLength is { } length
            ? length + resumeFrom
            : (long?)null;

        await using var source = await response.Content
            .ReadAsStreamAsync(cancellationToken).ConfigureAwait(false);

        await using var target = new FileStream(
            PartPath,
            resumeFrom > 0 ? FileMode.Append : FileMode.Create,
            FileAccess.Write,
            FileShare.None,
            bufferSize: 81920,
            useAsync: true);

        var buffer = new byte[81920];
        var written = resumeFrom;

        while (true)
        {
            var read = await source.ReadAsync(buffer, cancellationToken).ConfigureAwait(false);
            if (read == 0)
            {
                break;
            }

            await target.WriteAsync(buffer.AsMemory(0, read), cancellationToken).ConfigureAwait(false);
            written += read;

            // 下载占进度的 0–0.9，解压占 0.9–1.0。
            if (total is > 0)
            {
                BroadcastProgress(Math.Min(0.9, (double)written / total.Value * 0.9));
            }
        }

        await target.FlushAsync(cancellationToken).ConfigureAwait(false);
        target.Close();

        // 只有全部写完才改名：中途失败留下 .part，下次接着续。
        File.Move(PartPath, ZipPath, overwrite: true);
        BroadcastProgress(0.9, force: true);
    }

    /// <summary>解压并最后写完成标记。</summary>
    private void Extract()
    {
        // 先清掉上次的残留目录，避免旧文件混进新数据。
        if (Directory.Exists(ExtractDir))
        {
            Directory.Delete(ExtractDir, recursive: true);
        }

        Directory.CreateDirectory(ExtractDir);

        using (var archive = ZipFile.OpenRead(ZipPath))
        {
            var total = archive.Entries.Count;
            var done = 0;

            foreach (var entry in archive.Entries)
            {
                // 只取 yaml：zip 里还含图片与其他格式，全解会多占几百 MB。
                if (!entry.FullName.EndsWith(".yaml", StringComparison.OrdinalIgnoreCase))
                {
                    done++;
                    continue;
                }

                var destination = Path.GetFullPath(Path.Combine(ExtractDir, entry.FullName));

                // 防目录穿越：恶意 zip 里的 ../../ 能把文件写到缓存目录之外。
                if (!destination.StartsWith(
                    Path.GetFullPath(ExtractDir) + Path.DirectorySeparatorChar,
                    StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }

                Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
                entry.ExtractToFile(destination, overwrite: true);

                done++;
                if (total > 0)
                {
                    BroadcastProgress(0.9 + (double)done / total * 0.1);
                }
            }
        }

        // **标记最后写**：写在这里之前崩溃，下次会认为没解压过而重来，
        // 而不是拿着半份 YAML 去导入。
        var marker = new Marker(DateTimeOffset.UtcNow);
        File.WriteAllText(MarkerPath, JsonSerializer.Serialize(marker));

        BroadcastProgress(1.0, force: true);
    }

    private void BroadcastProgress(double value, bool force = false)
    {
        var now = Environment.TickCount64;
        IProgress<double>[] snapshot;
        lock (_subLock)
        {
            if (_subscribers.Count == 0)
            {
                return;
            }

            if (!force
                && now - _lastReportTicks < 200
                && Math.Abs(value - _lastReportedValue) < 0.01)
            {
                return;
            }

            _lastReportTicks = now;
            _lastReportedValue = value;
            snapshot = [.. _subscribers];
        }

        foreach (var sub in snapshot)
        {
            sub.Report(value);
        }
    }

    /// <summary>释放内部信号量（以及由本实例拥有的 HttpClient）。</summary>
    public void Dispose()
    {
        _gate.Dispose();
        if (_ownsHttpClient)
        {
            _http.Dispose();
        }
    }

    /// <summary>解压完成标记的内容。</summary>
    /// <param name="ExtractedAt">解压完成时间。</param>
    private sealed record Marker(DateTimeOffset ExtractedAt);
}
