using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Dialogs;

/// <summary>Selectable blueprint binding row in <see cref="BlueprintPickerViewModel"/>.</summary>
public sealed partial class BlueprintBindingCandidate : ObservableObject
{
    public BlueprintBindingCandidate(BlueprintRow row)
    {
        ArgumentNullException.ThrowIfNull(row);
        BlueprintId = row.Id;
        Name = row.Name ?? $"#{row.BlueprintTypeId}";
        IsBpo = row.IsBpo;
        TypeText = row.IsBpo ? "BPO" : $"BPC ({row.RunsLeft} 轮)";
        MeTeText = $"ME {row.MeLevel} / TE {row.TeLevel}";
        MaxRuns = row.IsBpo ? 999999 : Math.Max(1, row.RunsLeft);
    }

    public long BlueprintId { get; }
    public string Name { get; }
    public bool IsBpo { get; }
    public string TypeText { get; }
    public string MeTeText { get; }
    public int MaxRuns { get; }

    [ObservableProperty]
    public partial bool IsSelected { get; set; }

    [ObservableProperty]
    public partial int RunsAssigned { get; set; } = 1;
}

/// <summary>ViewModel for <c>BlueprintPickerWindow</c> (绑定蓝图弹窗).</summary>
public sealed partial class BlueprintPickerViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public BlueprintPickerViewModel(
        long planId,
        string blueprintName,
        int neededRuns,
        IBlueprintLibraryQuery? libraryQuery = null)
    {
        PlanId = planId;
        BlueprintName = blueprintName;
        NeededRuns = neededRuns;

        if (libraryQuery is not null)
        {
            foreach (var row in libraryQuery.ListAll())
            {
                var name = row.Name ?? row.ProductName ?? string.Empty;
                if (name.Contains(blueprintName, StringComparison.OrdinalIgnoreCase)
                    || string.IsNullOrWhiteSpace(blueprintName))
                {
                    Candidates.Add(new BlueprintBindingCandidate(row));
                }
            }
        }

        StatusText = Candidates.Count > 0
            ? $"找到 {Candidates.Count} 张匹配蓝图（计划需要 {neededRuns} 轮）"
            : "蓝图库中未找到匹配蓝图";
    }

    public long PlanId { get; }
    public string BlueprintName { get; }
    public int NeededRuns { get; }

    public ObservableCollection<BlueprintBindingCandidate> Candidates { get; } = [];

    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
