using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Dialogs;

/// <summary>One invention plan outcome row.</summary>
public sealed partial class InventionOutcomeRow : ObservableObject
{
    public InventionOutcomeRow(long planId, string productName, int attempts)
    {
        PlanId = planId;
        ProductName = productName;
        Attempts = Math.Max(1, attempts);
        SucceededCount = Math.Max(0, Attempts / 2);
    }

    public long PlanId { get; }
    public string ProductName { get; }
    public int Attempts { get; }

    [ObservableProperty]
    public partial int SucceededCount { get; set; }

    [ObservableProperty]
    public partial bool SkipPlan { get; set; }
}

/// <summary>ViewModel for <c>InventionOutcomeListWindow</c> (发明结果批量回填弹窗).</summary>
public sealed partial class InventionOutcomeListViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public InventionOutcomeListViewModel(IReadOnlyList<InventionOutcomeRow> rows)
    {
        foreach (var row in rows)
        {
            Rows.Add(row);
        }
    }

    public ObservableCollection<InventionOutcomeRow> Rows { get; } = [];

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
