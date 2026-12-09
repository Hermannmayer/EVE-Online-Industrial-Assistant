using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Procurement;

/// <summary>One procurement list row.</summary>
/// <param name="source">Source row.</param>
public sealed class ProcurementRowViewModel(ProcurementListRow source) : ViewModelBase
{
    /// <summary>Material name.</summary>
    public string Name => source.Name;

    /// <summary>Total need.</summary>
    public double Need => source.Need;

    /// <summary>Stock on hand.</summary>
    public double Owned => source.Owned;

    /// <summary>Quantity to buy.</summary>
    public double ToBuy => source.ToBuy;

    /// <summary>Unit price.</summary>
    public string PriceText => source.ToBuy > 0
        ? source.Price.ToString("N2", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Line subtotal.</summary>
    public string TotalText => source.ToBuy > 0
        ? source.Total.ToString("N0", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Line volume.</summary>
    public string VolumeText => source.ToBuy > 0
        ? source.Volume.ToString("N1", CultureInfo.InvariantCulture)
        : "—";

    /// <summary>Whether anything still needs buying.</summary>
    public bool NeedsBuying => source.ToBuy > 0;
}

/// <summary>Procurement helper page (v1 ProcurementWindow).</summary>
/// <remarks>
/// <para>
/// Two sections: materials still to buy, and materials already covered by stock.
/// Same split as v1, because "what do I still need" and "what is handled" are
/// different questions and mixing them makes the first one hard to answer.
/// </para>
/// <para>
/// The arithmetic is entirely in <see cref="Eve.Domain.Planning.PlanAggregation"/>;
/// this type only shapes rows for display.
/// </para>
/// </remarks>
public sealed partial class ProcurementViewModel : ViewModelBase
{
    private readonly IProcurementQuery? _query;

    /// <summary>Create the page.</summary>
    /// <param name="query">Procurement query; null means the database is unavailable.</param>
    public ProcurementViewModel(IProcurementQuery? query)
    {
        _query = query;
        StatusText = query is null ? "数据库不可用：请检查数据目录" : "就绪";
    }

    /// <summary>Materials still to buy.</summary>
    public ObservableCollection<ProcurementRowViewModel> ToBuy { get; } = [];

    /// <summary>Materials already covered by stock.</summary>
    public ObservableCollection<ProcurementRowViewModel> Covered { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Total cost line.</summary>
    [ObservableProperty]
    public partial string TotalCostText { get; set; } = "—";

    /// <summary>Total volume line.</summary>
    [ObservableProperty]
    public partial string TotalVolumeText { get; set; } = "—";

    private bool _loaded;

    /// <summary>Load once on first display (idempotent).</summary>
    /// <remarks>Side effect: reads user/bp/mkt/ref.</remarks>
    public void EnsureLoaded()
    {
        if (_loaded)
        {
            return;
        }

        _loaded = true;
        Reload();
    }

    /// <summary>Rebuild the list.</summary>
    /// <remarks>Side effect: reads user/bp/mkt/ref.</remarks>
    [RelayCommand]
    public void Reload()
    {
        ToBuy.Clear();
        Covered.Clear();

        if (_query is null)
        {
            StatusText = "数据库不可用：请检查数据目录";
            return;
        }

        try
        {
            var result = _query.Build();

            foreach (var row in result.Rows)
            {
                var vm = new ProcurementRowViewModel(row);
                if (vm.NeedsBuying)
                {
                    ToBuy.Add(vm);
                }
                else
                {
                    Covered.Add(vm);
                }
            }

            TotalCostText = result.TotalCost.ToString("N0", CultureInfo.InvariantCulture) + " ISK";
            TotalVolumeText = result.TotalVolume.ToString("N1", CultureInfo.InvariantCulture) + " m³";

            StatusText = result.PlanCount == 0
                ? "没有需要备料的计划。"
                : $"{result.PlanCount} 条在产计划 → {ToBuy.Count} 项待采购";
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>Whether the exception came from SQLite.</summary>
    /// <param name="exception">Exception.</param>
    /// <returns>True for database failures.</returns>
    /// <remarks>
    /// Matched by namespace rather than by referencing SqliteException:
    /// the Presentation layer does not reference Microsoft.Data.Sqlite.
    /// </remarks>
    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}