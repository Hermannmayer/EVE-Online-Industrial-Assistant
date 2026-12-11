using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>BatchCostPriceDialog</c> (批量设置成本价弹窗).</summary>
public sealed partial class BatchCostPriceViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public BatchCostPriceViewModel(int selectedCount)
    {
        SelectedCount = selectedCount;
    }

    public int SelectedCount { get; }

    /// <summary>0 = 手动固定单价, 1 = 市价 × 折扣%.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(IsFixedMode))]
    [NotifyPropertyChangedFor(nameof(IsMarketDiscountMode))]
    public partial int ModeIndex { get; set; } = 1;

    public bool IsFixedMode => ModeIndex == 0;
    public bool IsMarketDiscountMode => ModeIndex == 1;

    [ObservableProperty]
    public partial decimal FixedCostPrice { get; set; }

    [ObservableProperty]
    public partial decimal DiscountPercent { get; set; } = 90m;

    [RelayCommand]
    private void SelectFixedMode() => ModeIndex = 0;

    [RelayCommand]
    private void SelectMarketDiscountMode() => ModeIndex = 1;

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
