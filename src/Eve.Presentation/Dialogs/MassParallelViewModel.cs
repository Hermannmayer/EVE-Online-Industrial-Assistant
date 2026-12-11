using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>MassParallelWindow</c> (批量调整并行数).</summary>
public sealed partial class MassParallelViewModel : ViewModelBase
{
    public Action<bool?>? RequestClose { get; set; }

    public MassParallelViewModel(int targetPlanCount, int defaultParallels = 1)
    {
        TargetPlanCount = targetPlanCount;
        Parallels = Math.Max(1, defaultParallels);
    }

    public int TargetPlanCount { get; }

    [ObservableProperty]
    public partial decimal Parallels { get; set; } = 1m;

    [ObservableProperty]
    public partial bool OnlyPending { get; set; } = true;

    [RelayCommand]
    private void Confirm() => RequestClose?.Invoke(true);

    [RelayCommand]
    private void Cancel() => RequestClose?.Invoke(false);
}
