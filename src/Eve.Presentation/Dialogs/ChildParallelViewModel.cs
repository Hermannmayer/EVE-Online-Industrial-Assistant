using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Plans;

namespace Eve.Presentation.Dialogs;

/// <summary>Row in <see cref="ChildParallelViewModel"/>.</summary>
public sealed partial class ChildParallelItem : ObservableObject
{
    public ChildParallelItem(PlanRowViewModel row)
    {
        ArgumentNullException.ThrowIfNull(row);
        PlanId = row.Id;
        ProductName = row.ProductName;
        Runs = row.RunsValue;
        Parallels = Math.Max(1, row.ParallelsValue);
    }

    public long PlanId { get; }
    public string ProductName { get; }
    public int Runs { get; }

    [ObservableProperty]
    public partial int Parallels { get; set; }
}

/// <summary>ViewModel for <c>ChildParallelWindow</c> (子计划智能并行数调整).</summary>
public sealed partial class ChildParallelViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public ChildParallelViewModel(string parentName, IReadOnlyList<PlanRowViewModel> childRows)
    {
        ParentName = parentName;
        foreach (var row in childRows)
        {
            Items.Add(new ChildParallelItem(row));
        }
    }

    public string ParentName { get; }
    public ObservableCollection<ChildParallelItem> Items { get; } = [];

    [ObservableProperty]
    public partial int MaxHoursTarget { get; set; } = 24;

    [RelayCommand]
    private void AutoBalance()
    {
        foreach (var item in Items)
        {
            item.Parallels = Math.Clamp(Math.Max(1, item.Runs / 10), 1, 10);
        }
    }

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
