using Eve.Application.Sde;
using Eve.Domain.Sde;
using Eve.Infrastructure.Data;

namespace Eve.Infrastructure.Sde;

/// <summary>把四条 SDE 导入串起来。</summary>
/// <remarks>
/// <para>
/// **每条导入独立捕获异常**：四条写的是不同表、依赖不同文件，
/// 一条因为文件缺失失败不该让其余三条白做 —— 用户至少能拿到部分数据。
/// </para>
/// <para>
/// 进度分四段：下载 0–0.6（112 MB 占大头）、解压 0.6–0.7、
/// 后续三条导入各占 0.1。这样进度条走得均匀，不会「前 90% 一动不动然后瞬间完成」。
/// </para>
/// </remarks>
public sealed class SdeImportService : ISdeImportService
{
    private readonly ISdeDownloader _downloader;
    private readonly EveDatabase _database;

    /// <summary>创建服务。</summary>
    /// <param name="downloader">下载器。</param>
    /// <param name="database">连接工厂。</param>
    public SdeImportService(ISdeDownloader downloader, EveDatabase database)
    {
        ArgumentNullException.ThrowIfNull(downloader);
        ArgumentNullException.ThrowIfNull(database);
        _downloader = downloader;
        _database = database;
    }

    /// <inheritdoc />
    public async Task<SdeState> GetStateAsync(CancellationToken cancellationToken = default)
    {
        var status = await _downloader.GetStatusAsync(cancellationToken).ConfigureAwait(false);

        return new SdeState(
            IsDownloaded: status.ZipBytes > 0,
            Bytes: status.ZipBytes,
            IsExtracted: status.IsReady,
            ExtractedAt: status.ExtractedAt,
            ZipPath: status.ZipPath);
    }

    /// <inheritdoc />
    public async Task<SdeImportSummary> ImportAllAsync(
        IProgress<double>? progress = null,
        IProgress<string>? status = null,
        CancellationToken cancellationToken = default)
    {
        status?.Report("检查 SDE 缓存…");

        // 下载与解压占前 70%：112 MB 是整段流程里最慢的部分。
        var downloadProgress = new Progress<double>(value => progress?.Report(value * 0.7));

        var root = await _downloader.EnsureAsync(downloadProgress, cancellationToken)
            .ConfigureAwait(false);

        status?.Report("导入物品…");
        var items = TryRun(() => new SdeItemImporter(_database).Import(root));
        progress?.Report(0.75);

        status?.Report("导入蓝图…");
        var blueprints = TryRun(() => new SdeBlueprintImporter(_database).Import(root, null, cancellationToken))
            ?? SdeBlueprintImportResult.Empty;
        progress?.Report(0.85);

        status?.Report("导入空间站…");
        var stations = TryRun(() => new SdeStationImporter(_database).Import(root, null, cancellationToken));
        progress?.Report(0.92);

        status?.Report("导入地图…");
        var map = TryRun(() => new SdeMapImporter(_database).Import(root, null, cancellationToken))
            ?? SdeMapImportResult.Empty;
        progress?.Report(1.0);

        status?.Report("完成");

        return new SdeImportSummary(
            items,
            blueprints.Products,
            blueprints.Materials,
            blueprints.Activities,
            stations,
            map.Regions,
            map.Constellations,
            map.Systems);
    }

    /// <summary>跑一条导入；失败返回 0 而不是让整轮失败。</summary>
    private static int TryRun(Func<int> action)
    {
        try
        {
            return action();
        }
        catch (IOException)
        {
            return 0;
        }
        catch (InvalidOperationException)
        {
            return 0;
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            return 0;
        }
        catch (YamlDotNet.Core.YamlException)
        {
            return 0;
        }
    }

    private static SdeBlueprintImportResult TryRun(Func<SdeBlueprintImportResult> action)
    {
        try
        {
            return action();
        }
        catch (IOException)
        {
            return SdeBlueprintImportResult.Empty;
        }
        catch (InvalidOperationException)
        {
            return SdeBlueprintImportResult.Empty;
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            return SdeBlueprintImportResult.Empty;
        }
        catch (YamlDotNet.Core.YamlException)
        {
            return SdeBlueprintImportResult.Empty;
        }
    }

    private static SdeMapImportResult TryRun(Func<SdeMapImportResult> action)
    {
        try
        {
            return action();
        }
        catch (IOException)
        {
            return SdeMapImportResult.Empty;
        }
        catch (InvalidOperationException)
        {
            return SdeMapImportResult.Empty;
        }
        catch (Microsoft.Data.Sqlite.SqliteException)
        {
            return SdeMapImportResult.Empty;
        }
        catch (YamlDotNet.Core.YamlException)
        {
            return SdeMapImportResult.Empty;
        }
    }
}
