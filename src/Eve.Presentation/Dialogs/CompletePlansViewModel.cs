using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Presentation.Plans;

namespace Eve.Presentation.Dialogs;

/// <summary>Row in <see cref="CompletePlansViewModel"/>.</summary>
public sealed partial class CompletePlanCandidate : ObservableObject
{
    public CompletePlanCandidate(PlanRowViewModel row, IReadOnlyList<string> hangars)
    {
        ArgumentNullException.ThrowIfNull(row);
        PlanId = row.Id;
        ProductName = row.ProductName;
        OutputText = row.OutputText;
        IsInvention = row.BlueprintText.Contains("发明", StringComparison.OrdinalIgnoreCase);
        Hangars = hangars;
        TargetHangar = hangars.Count > 0 ? hangars[0] : "成品机库";
    }

    public long PlanId { get; }
    public string ProductName { get; }
    public string OutputText { get; }
    public bool IsInvention { get; }
    public IReadOnlyList<string> Hangars { get; }

    [ObservableProperty]
    public partial string TargetHangar { get; set; } = string.Empty;

    [ObservableProperty]
    public partial bool Include { get; set; } = true;
}

/// <summary>ViewModel for <c>CompletePlansWindow</c> (全部下线确认弹窗).</summary>
public sealed partial class CompletePlansViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public CompletePlansViewModel(IReadOnlyList<PlanRowViewModel> readyPlans, IReadOnlyList<string>? hangars = null)
    {
        var hangarList = hangars is { Count: > 0 } ? hangars : ["成品机库", "主材料机库"];
        foreach (var p in readyPlans)
        {
            Plans.Add(new CompletePlanCandidate(p, hangarList));
        }
    }

    public ObservableCollection<CompletePlanCandidate> Plans { get; } = [];

    public bool HasInventionPlans => Plans.Any(p => p.Include && p.IsInvention);

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
