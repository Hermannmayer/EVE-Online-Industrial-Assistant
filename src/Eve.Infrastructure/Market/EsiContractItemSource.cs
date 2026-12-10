using System.Globalization;
using System.Net;
using System.Text.Json;
using System.Text.Json.Nodes;
using Eve.Application.Market;

namespace Eve.Infrastructure.Market;

/// <summary>Reads one contract's item list from ESI.</summary>
/// <remarks>
/// <para>
/// Two outcomes are deliberately not errors. A 404 or 403 means the contract was taken or
/// expired between the listing and this call -- normal on a public contract board, and the
/// caller marks it done rather than retrying forever. Anything else (5xx, network, malformed
/// JSON) throws, because that one <i>is</i> worth retrying and a silent empty list would be
/// recorded as "this contract has no items", which reads as worthless in every scan.
/// </para>
/// <para>
/// Pagination follows X-Pages on the first response. The item endpoint returns every item of
/// a contract, and a fully loaded industrial contract can exceed 1,000 rows -- one page is not
/// enough.
/// </para>
/// </remarks>
public sealed class EsiContractItemSource : IContractItemSource
{
    private const string BaseUrl = "https://esi.evetech.net/latest";

    /// <summary>Page cap, matched to the listing fetch so a bad header cannot loop forever.</summary>
    private const int MaxPages = 20;

    private readonly HttpClient _http;

    /// <summary>Create the source.</summary>
    /// <param name="http">HTTP client.</param>
    public EsiContractItemSource(HttpClient http)
    {
        ArgumentNullException.ThrowIfNull(http);
        _http = http;
    }

    /// <inheritdoc />
    public async Task<ContractItemsFetch> FetchAsync(long contractId, CancellationToken ct = default)
    {
        if (contractId <= 0)
        {
            return new ContractItemsFetch(false, []);
        }

        var items = new List<ContractItemRow>();
        var totalPages = 1;

        for (var page = 1; page <= Math.Min(totalPages, MaxPages); page++)
        {
            ct.ThrowIfCancellationRequested();

            var url = string.Create(
                CultureInfo.InvariantCulture,
                $"{BaseUrl}/contracts/public/items/{contractId}/?page={page}");

            using var response = await _http.GetAsync(url, ct).ConfigureAwait(false);

            if (response.StatusCode is HttpStatusCode.NotFound or HttpStatusCode.Forbidden)
            {
                return new ContractItemsFetch(false, []);
            }

            if (!response.IsSuccessStatusCode)
            {
                throw new HttpRequestException(
                    string.Create(
                        CultureInfo.InvariantCulture,
                        $"ESI 合同物品请求失败：{contractId} 第 {page} 页 HTTP {(int)response.StatusCode}"));
            }

            if (page == 1 && response.Headers.TryGetValues("X-Pages", out var pages))
            {
                var first = pages.FirstOrDefault();
                if (int.TryParse(first, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed)
                    && parsed > 0)
                {
                    totalPages = parsed;
                }
            }

            var text = await response.Content.ReadAsStringAsync(ct).ConfigureAwait(false);

            JsonNode? node;
            try
            {
                node = JsonNode.Parse(text);
            }
            catch (JsonException ex)
            {
                throw new HttpRequestException("ESI 合同物品返回的不是 JSON：" + ex.Message, ex);
            }

            if (node is not JsonArray array)
            {
                throw new HttpRequestException("ESI 合同物品返回的不是数组");
            }

            foreach (var entry in array)
            {
                if (entry is JsonObject row)
                {
                    items.Add(Map(row));
                }
            }
        }

        return new ContractItemsFetch(true, items);
    }

    private static ContractItemRow Map(JsonObject row) =>
        new(
            RecordId: Long(row, "record_id"),
            ItemId: row["item_id"] is JsonValue itemId && itemId.TryGetValue<long>(out var parsedId)
                ? parsedId
                : null,
            TypeId: (int)Long(row, "type_id"),
            Quantity: Long(row, "quantity"),
            IsIncluded: Bool(row, "is_included", fallback: true),
            IsBlueprintCopy: Bool(row, "is_blueprint_copy", fallback: false),
            MaterialEfficiency: (int)Long(row, "material_efficiency"),
            TimeEfficiency: (int)Long(row, "time_efficiency"),

            // ESI 的键是 runs，不是 run。读错会让所有蓝图拷贝的可运行数恒为 1 ——
            // v1 源码在 save_items_batch 上专门写了这句。
            Runs: (int)Math.Max(1, Long(row, "runs", fallback: 1)));

    private static long Long(JsonObject row, string key, long fallback = 0)
    {
        if (row[key] is not JsonValue value)
        {
            return fallback;
        }

        if (value.TryGetValue<long>(out var asLong))
        {
            return asLong;
        }

        return value.TryGetValue<double>(out var asDouble) ? (long)asDouble : fallback;
    }

    private static bool Bool(JsonObject row, string key, bool fallback)
    {
        if (row[key] is not JsonValue value)
        {
            return fallback;
        }

        return value.TryGetValue<bool>(out var asBool) ? asBool : fallback;
    }
}
