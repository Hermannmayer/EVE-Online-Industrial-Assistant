using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Text.Json;
using Eve.Application.Esi;

namespace Eve.Infrastructure.Esi;

/// <summary>ESI 业务端点的 HTTP 客户端。</summary>
/// <remarks>
/// <para>错误分类严格照 v1 的口径（<c>esi_skill_worker._get_json</c>）：</para>
/// <list type="number">
/// <item><description>401 → 抛 Unauthorized，由调用方刷新令牌后重试。</description></item>
/// <item><description>403 → 抛 MissingScope 并带上<b>该接口</b>的 scope 提示。</description></item>
/// <item><description>429 → 按 Retry-After 退避重试**一次**；再 429 就抛 RateLimited。</description></item>
/// </list>
/// <para>
/// v1 只重试一次 429，这里保持一致：无限重试在限流下只会把客户端拖死，
/// 而用户宁可看到「稍后再试」也不愿界面卡住。
/// </para>
/// </remarks>
public sealed class EsiApiClient : IEsiApi
{
    private const string BaseUrl = "https://esi.evetech.net/latest/";

    /// <summary>429 退避的上限秒数（v1 也是 60）。</summary>
    private const int MaxRetryAfterSeconds = 60;

    private static readonly JsonSerializerOptions SerializerOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        PropertyNameCaseInsensitive = true,
    };

    private readonly HttpClient _http;

    /// <summary>创建客户端。</summary>
    /// <param name="http">HTTP 客户端。</param>
    public EsiApiClient(HttpClient http)
    {
        ArgumentNullException.ThrowIfNull(http);
        _http = http;
    }

    /// <inheritdoc />
    public async Task<T?> GetAsync<T>(
        string relativeUrl,
        string accessToken,
        string scopeHint,
        CancellationToken cancellationToken = default)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(relativeUrl);
        ArgumentException.ThrowIfNullOrWhiteSpace(accessToken);
        ArgumentNullException.ThrowIfNull(scopeHint);

        var url = relativeUrl.StartsWith("http", StringComparison.OrdinalIgnoreCase)
            ? relativeUrl
            : BaseUrl + relativeUrl.TrimStart('/');

        for (var attempt = 0; ; attempt++)
        {
            using var request = new HttpRequestMessage(HttpMethod.Get, url);
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
            request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

            HttpResponseMessage response;
            try
            {
                response = await _http.SendAsync(request, cancellationToken).ConfigureAwait(false);
            }
            catch (HttpRequestException ex)
            {
                throw new EsiRequestException(EsiFailure.Network, "无法连接 ESI。", ex);
            }
            catch (TaskCanceledException ex) when (!cancellationToken.IsCancellationRequested)
            {
                throw new EsiRequestException(EsiFailure.Network, "ESI 请求超时。", ex);
            }

            using (response)
            {
                if (response.StatusCode == HttpStatusCode.Unauthorized)
                {
                    throw new EsiRequestException(EsiFailure.Unauthorized, "访问令牌已失效。");
                }

                if (response.StatusCode == HttpStatusCode.Forbidden)
                {
                    // 文案里带上**这个接口**需要的 scope：写死通用提示会把用户引去勾错的权限。
                    throw new EsiRequestException(
                        EsiFailure.MissingScope,
                        $"授权缺少「{scopeHint}」权限，请到开发者应用勾选后重新授权。",
                        scopeHint);
                }

                if (response.StatusCode == HttpStatusCode.TooManyRequests)
                {
                    if (attempt > 0)
                    {
                        throw new EsiRequestException(EsiFailure.RateLimited, "ESI 限流，请稍后再试。");
                    }

                    await DelayForRetryAfterAsync(response, cancellationToken).ConfigureAwait(false);
                    continue;
                }

                if (!response.IsSuccessStatusCode)
                {
                    throw new EsiRequestException(
                        EsiFailure.Server,
                        $"ESI 返回 {(int)response.StatusCode}。");
                }

                var body = await response.Content.ReadAsStringAsync(cancellationToken).ConfigureAwait(false);
                if (string.IsNullOrWhiteSpace(body))
                {
                    return default;
                }

                try
                {
                    return JsonSerializer.Deserialize<T>(body, SerializerOptions);
                }
                catch (JsonException ex)
                {
                    throw new EsiRequestException(
                        EsiFailure.Server,
                        "ESI 响应格式与预期不符。",
                        ex);
                }
            }
        }
    }

    /// <summary>按 Retry-After 头等待；头缺失或非法时退到 5 秒。</summary>
    private static async Task DelayForRetryAfterAsync(
        HttpResponseMessage response,
        CancellationToken cancellationToken)
    {
        var seconds = 5;
        if (response.Headers.TryGetValues("Retry-After", out var values)
            && int.TryParse(values.FirstOrDefault(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed))
        {
            seconds = parsed;
        }

        // 封顶：服务端偶尔会给很大的值，等太久不如直接告诉用户稍后再试。
        seconds = Math.Clamp(seconds, 1, MaxRetryAfterSeconds);
        await Task.Delay(TimeSpan.FromSeconds(seconds), cancellationToken).ConfigureAwait(false);
    }
}
