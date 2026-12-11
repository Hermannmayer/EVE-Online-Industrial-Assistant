using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Presentation.Plans;

namespace Eve.Presentation.Dialogs;

/// <summary>One node in the BOM &amp; cost breakdown tree.</summary>
/// <param name="Name">Item or component name.</param>
/// <param name="Quantity">Required quantity.</param>
/// <param name="UnitCost">Unit cost (ISK).</param>
/// <param name="TotalCost">Subtotal cost (ISK).</param>
/// <param name="IsSubAssembly">Whether this component can be decomposed into a child plan.</param>
public sealed class BomNodeRow(
    string Name,
    double Quantity,
    decimal UnitCost,
    decimal TotalCost,
    bool IsSubAssembly)
{
    /// <summary>Display name.</summary>
    public string Name { get; } = Name;

    /// <summary>Formatted quantity.</summary>
    public string QuantityText { get; } = Quantity.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Formatted unit cost.</summary>
    public string UnitCostText { get; } = UnitCost.ToString("N2", CultureInfo.InvariantCulture);

    /// <summary>Formatted total cost.</summary>
    public string TotalCostText { get; } = TotalCost.ToString("N0", CultureInfo.InvariantCulture);

    /// <summary>Badge text indicating self-make vs buy.</summary>
    public string SourceBadge { get; } = IsSubAssembly ? "可自制" : "外购";
}

/// <summary>ViewModel for <c>BomBreakdownWindow</c> (BOM 逐级展开 + 成本分解).</summary>
public sealed partial class BomBreakdownViewModel : ViewModelBase
{
    private readonly IPlanDecomposePreviewQuery? _previewQuery;
    private readonly long _planId;

    /// <summary>Optional close callback invoked by the host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the BOM breakdown ViewModel.</summary>
    /// <param name="plan">Target production plan row, or null for empty preview.</param>
    /// <param name="previewQuery">Optional decompose preview query.</param>
    public BomBreakdownViewModel(
        PlanRowViewModel? plan = null,
        IPlanDecomposePreviewQuery? previewQuery = null)
    {
        _previewQuery = previewQuery;
        _planId = plan?.Id ?? 0;
        ProductTitle = plan?.ProductName ?? "BOM 成本分解";
        RunsSummary = plan is null ? string.Empty : $"计划 #{plan.Id} · {plan.RunsText} 流程 · 利润 {plan.ProfitText}";
        MaterialCostText = plan?.MakeCostText ?? "—";
        ProfitText = plan?.ProfitText ?? "—";
    }

    /// <summary>Header product title.</summary>
    public string ProductTitle { get; }

    /// <summary>Runs and summary line.</summary>
    public string RunsSummary { get; }

    /// <summary>Material / make cost per unit.</summary>
    public string MaterialCostText { get; }

    /// <summary>Estimated net profit.</summary>
    public string ProfitText { get; }

    /// <summary>BOM breakdown rows.</summary>
    public ObservableCollection<BomNodeRow> Nodes { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    /// <summary>Loads BOM breakdown nodes.</summary>
    [RelayCommand]
    public Task LoadAsync()
    {
        Nodes.Clear();
        if (_previewQuery is null || _planId <= 0)
        {
            StatusText = "当前计划暂无可展开的子组件。";
            return Task.CompletedTask;
        }

        try
        {
            var preview = _previewQuery.Preview(_planId);
            foreach (var item in preview.Children)
            {
                Nodes.Add(new BomNodeRow(
                    item.Name,
                    item.NeededQuantity,
                    0m,
                    0m,
                    item.HasBlueprint));
            }

            StatusText = Nodes.Count > 0 ? $"已展开 {Nodes.Count} 项 BOM 组件" : "无子组件可展开（原材料直购）。";
        }
        catch (InvalidOperationException ex)
        {
            StatusText = $"展开失败：{ex.Message}";
        }

        return Task.CompletedTask;
    }

    /// <summary>Closes the dialog.</summary>
    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);
}
