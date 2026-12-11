using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Schema;

namespace Eve.Presentation.Dialogs;

/// <summary>初始化向导单行步骤状态。</summary>
public sealed partial class InitStepRowViewModel : ObservableObject
{
    public InitStepRowViewModel(InitStepDescriptor descriptor)
    {
        Key = descriptor.Key;
        Name = descriptor.Name;
        Critical = descriptor.Critical;
    }

    public string Key { get; }

    public string Name { get; }

    public bool Critical { get; }

    public string CriticalLabel => Critical ? "必需" : "可选";

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(StatusIcon))]
    public partial InitStepState State { get; set; } = InitStepState.Pending;

    [ObservableProperty]
    public partial double Progress { get; set; }

    [ObservableProperty]
    public partial string Message { get; set; } = "等待执行";

    [ObservableProperty]
    public partial string ElapsedText { get; set; } = string.Empty;

    public string StatusIcon => State switch
    {
        InitStepState.Pending => "○",
        InitStepState.Running => "⏳",
        InitStepState.Completed => "✓",
        InitStepState.Failed => "✕",
        InitStepState.Skipped => "⏭",
        InitStepState.Cancelled => "■",
        _ => "○",
    };
}

/// <summary>10 步 DAG 数据初始化向导 ViewModel。</summary>
public sealed partial class InitWizardViewModel : ViewModelBase, IDisposable
{
    private readonly IInitPipelineService _pipeline;
    private CancellationTokenSource? _cts;

    public InitWizardViewModel(IInitPipelineService pipeline, bool autoMode = false, string? logDirectory = null)
    {
        ArgumentNullException.ThrowIfNull(pipeline);
        _pipeline = pipeline;
        AutoMode = autoMode;
        LogDirectory = logDirectory;

        foreach (var step in _pipeline.Steps)
        {
            Steps.Add(new InitStepRowViewModel(step));
        }

        SummaryText = autoMode
            ? "检测到首次启动或核心数据尚未就绪，请点击「开始初始化」下载并构建本地数据库。"
            : "可在此重新检测、补齐或更新本地静态数据与基础行情。";
    }

    public bool AutoMode { get; }

    public string? LogDirectory { get; }

    public ObservableCollection<InitStepRowViewModel> Steps { get; } = [];

    [ObservableProperty]
    public partial double OverallProgress { get; set; }

    [ObservableProperty]
    public partial string SummaryText { get; set; } = string.Empty;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(StartCommand))]
    [NotifyCanExecuteChangedFor(nameof(ForceReinitCommand))]
    [NotifyCanExecuteChangedFor(nameof(RetryFailedCommand))]
    public partial bool IsRunning { get; set; }

    public bool AllStepsReady => Steps.Count > 0 && Steps.All(s => s.State == InitStepState.Completed);

    public string StartButtonText => AllStepsReady
        ? "全部已就绪"
        : (Steps.Any(s => s.State == InitStepState.Completed) ? "补齐未完成项" : "开始初始化");

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(EnterMainCommand))]
    public partial bool CanEnterMain { get; set; } = true;

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(RetryFailedCommand))]
    public partial bool HasFailedSteps { get; set; }

    /// <summary>当向导完成或用户选择进入主界面时触发。</summary>
    public event Action<bool>? CloseRequested;

    /// <summary>检测当前已就绪的步骤并更新状态。</summary>
    public async Task RefreshStepStatusAsync()
    {
        if (IsRunning)
        {
            return;
        }

        var details = await _pipeline.CheckStepDetailsAsync();
        foreach (var row in Steps)
        {
            if (details.TryGetValue(row.Key, out var detail))
            {
                if (detail.IsReady)
                {
                    row.State = InitStepState.Completed;
                    row.Progress = 1.0;
                }
                else
                {
                    row.State = InitStepState.Pending;
                    row.Progress = 0;
                }

                row.Message = detail.DetailMessage;
            }
        }

        UpdateOverallProgress();
        NotifyStepSummaryProperties();

        var missing = Steps.Where(s => s.State != InitStepState.Completed).ToList();
        SummaryText = missing.Count == 0
            ? $"数据完整（{Steps.Count}/{Steps.Count} 项已就绪），无需重复初始化，可直接关闭或进入主界面。"
            : $"检测到 {missing.Count} 项未就绪：{string.Join("、", missing.Select(s => s.Name))}，点击「补齐未完成项」仅执行缺失步骤。";
    }

    private void NotifyStepSummaryProperties()
    {
        OnPropertyChanged(nameof(AllStepsReady));
        OnPropertyChanged(nameof(StartButtonText));
        StartCommand.NotifyCanExecuteChanged();
        ForceReinitCommand.NotifyCanExecuteChanged();
    }

    /// <summary>取消正在运行的初始化任务。</summary>
    public void CancelRunning() => _cts?.Cancel();

    [RelayCommand(CanExecute = nameof(CanStart))]
    private Task StartAsync()
    {
        var remaining = Steps
            .Where(s => s.State != InitStepState.Completed)
            .Select(s => s.Key)
            .ToHashSet(StringComparer.Ordinal);
        if (remaining.Count == 0)
        {
            SummaryText = $"所有 {Steps.Count} 项数据均已验证完整，无需重复初始化。";
            NotifyStepSummaryProperties();
            return Task.CompletedTask;
        }

        return RunPipelineAsync(onlySteps: remaining);
    }

    private bool CanStart() => !IsRunning && !AllStepsReady;

    [RelayCommand(CanExecute = nameof(CanForceReinit))]
    private Task ForceReinitAsync() => RunPipelineAsync(onlySteps: null);

    private bool CanForceReinit() => !IsRunning;

    [RelayCommand(CanExecute = nameof(CanRetryFailed))]
    private Task RetryFailedAsync()
    {
        var failedKeys = Steps
            .Where(s => s.State is InitStepState.Failed or InitStepState.Cancelled or InitStepState.Skipped)
            .Select(s => s.Key)
            .ToHashSet(StringComparer.Ordinal);
        return failedKeys.Count == 0
            ? Task.CompletedTask
            : RunPipelineAsync(onlySteps: failedKeys);
    }

    private bool CanRetryFailed() => !IsRunning && HasFailedSteps;

    [RelayCommand(CanExecute = nameof(CanEnterMainCommand))]
    private void EnterMain()
    {
        _cts?.Cancel();
        CloseRequested?.Invoke(true);
    }

    private bool CanEnterMainCommand() => !IsRunning || CanEnterMain;

    private async Task RunPipelineAsync(IReadOnlySet<string>? onlySteps)
    {
        if (IsRunning)
        {
            return;
        }

        IsRunning = true;
        HasFailedSteps = false;
        CanEnterMain = !AutoMode;
        SummaryText = "正在并发初始化本地数据（112MB SDE 仅下载一次）…";

        _cts?.Dispose();
        _cts = new CancellationTokenSource();

        foreach (var row in Steps)
        {
            if (onlySteps is null || onlySteps.Contains(row.Key))
            {
                row.State = InitStepState.Pending;
                row.Progress = 0;
                row.Message = "等待执行";
                row.ElapsedText = string.Empty;
            }
        }

        UpdateOverallProgress();

        var progress = new Progress<InitStepProgress>(report =>
        {
            var row = Steps.FirstOrDefault(s => s.Key == report.Key);
            if (row is null)
            {
                return;
            }

            row.State = report.State;
            row.Progress = report.Progress;
            row.Message = report.Message;
            if (report.Elapsed is { } elapsed)
            {
                row.ElapsedText = $"{elapsed.TotalSeconds:F1}s";
            }

            UpdateOverallProgress();
        });

        bool allCriticalOk;
        try
        {
            allCriticalOk = await _pipeline.RunAsync(onlySteps, progress, _cts.Token);
        }
        catch (OperationCanceledException)
        {
            allCriticalOk = false;
        }
        finally
        {
            IsRunning = false;
        }

        HasFailedSteps = Steps.Any(s => s.State is InitStepState.Failed or InitStepState.Cancelled);
        UpdateOverallProgress();
        NotifyStepSummaryProperties();

        if (allCriticalOk)
        {
            CanEnterMain = true;
            SummaryText = HasFailedSteps
                ? "关键步骤已全部就绪（部分非必需步骤可稍后重试），请点击「进入主界面」继续。"
                : "全部必需步骤已就绪，请点击「进入主界面」继续。";
        }
        else
        {
            CanEnterMain = true; // 允许降级进入，也可点重试失败项
            SummaryText = "部分关键步骤未完成，请检查网络后点击「重试失败项」，或直接进入主界面。";
        }
    }

    private void UpdateOverallProgress()
    {
        if (Steps.Count == 0)
        {
            OverallProgress = 0;
            return;
        }

        var sum = Steps.Sum(s => s.State is InitStepState.Completed or InitStepState.Skipped ? 1.0 : Math.Clamp(s.Progress, 0, 1));
        OverallProgress = Math.Round(sum / Steps.Count * 100.0, 1);
    }

    public void Dispose()
    {
        _cts?.Cancel();
        _cts?.Dispose();
    }
}
