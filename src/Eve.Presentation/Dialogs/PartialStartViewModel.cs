using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>PartialStartWindow</c> (部分启动产线弹窗).</summary>
public sealed partial class PartialStartViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public PartialStartViewModel(long planId, string productName, int totalParallels)
    {
        PlanId = planId;
        ProductName = productName;
        TotalParallels = Math.Max(1, totalParallels);
        LinesToStart = TotalParallels;
    }

    public long PlanId { get; }
    public string ProductName { get; }
    public decimal TotalParallels { get; }

    [ObservableProperty]
    public partial decimal LinesToStart { get; set; } = 1m;

    public string SummaryText => $"计划 #{PlanId}（{ProductName}）共 {TotalParallels} 条并行线，本次启动 {LinesToStart} 条。";

    partial void OnLinesToStartChanged(decimal value) => OnPropertyChanged(nameof(SummaryText));

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
