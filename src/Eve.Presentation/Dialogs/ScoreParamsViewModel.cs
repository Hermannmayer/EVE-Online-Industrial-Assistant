using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>ScoreParamsWindow</c> (评分参数配置弹窗).</summary>
public sealed partial class ScoreParamsViewModel : ViewModelBase
{
    private static readonly int[] RegionIds = [.. Eve.Domain.Market.TradeHubs.All.Select(h => h.RegionId)];
    private static readonly string[] QuoteTypes = ["buy", "sell"];

    /// <summary>Optional close callback.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates a score parameters dialog.</summary>
    public ScoreParamsViewModel(ScoringParams? current = null, string modeLabel = "制造评分")
    {
        ModeLabel = modeLabel;
        var p = current ?? new ScoringParams();
        SelectedRegionIndex = Math.Max(0, Array.IndexOf(RegionIds, p.RegionId));
        SelectedMaterialQuoteIndex = Math.Max(0, Array.IndexOf(QuoteTypes, p.MaterialPriceType));
        SelectedProductQuoteIndex = Math.Max(0, Array.IndexOf(QuoteTypes, p.ProductPriceType));
        MeLevel = p.MeLevel;
        MaxResults = p.MaxResults;
    }

    /// <summary>Current mode title.</summary>
    public string ModeLabel { get; }

    /// <summary>Available trade hub names.</summary>
    public IReadOnlyList<string> RegionNames { get; } =
        [.. Eve.Domain.Market.TradeHubs.All.Select(h => h.FullName)];

    /// <summary>Quote side labels.</summary>
    public IReadOnlyList<string> QuoteLabels { get; } = ["买一 (Buy)", "卖一 (Sell)"];

    [ObservableProperty]
    public partial int SelectedRegionIndex { get; set; }

    [ObservableProperty]
    public partial int SelectedMaterialQuoteIndex { get; set; }

    [ObservableProperty]
    public partial int SelectedProductQuoteIndex { get; set; } = 1;

    [ObservableProperty]
    public partial decimal MeLevel { get; set; }

    [ObservableProperty]
    public partial decimal MaxResults { get; set; } = 300m;

    /// <summary>Builds the resulting <see cref="ScoringParams"/>.</summary>
    public ScoringParams BuildParams() => new(
        RegionId: RegionIds[Math.Clamp(SelectedRegionIndex, 0, RegionIds.Length - 1)],
        MaterialPriceType: QuoteTypes[Math.Clamp(SelectedMaterialQuoteIndex, 0, QuoteTypes.Length - 1)],
        ProductPriceType: QuoteTypes[Math.Clamp(SelectedProductQuoteIndex, 0, QuoteTypes.Length - 1)],
        MeLevel: Math.Clamp((int)Math.Round(MeLevel), 0, 10),
        MaxResults: Math.Clamp((int)Math.Round(MaxResults), 20, 2000));

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
