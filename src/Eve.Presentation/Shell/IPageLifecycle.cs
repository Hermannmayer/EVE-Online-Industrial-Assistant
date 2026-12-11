namespace Eve.Presentation.Shell;

/// <summary>页面生命周期钩子：由 MainWindowViewModel.NavigateTo 在切页时按固定时序调用。</summary>
public interface IPageLifecycle
{
    /// <summary>返回本页当前应显示在壳层状态栏的文案；返回 null 时沿用默认文案。</summary>
    string? UpdateStatusBar() => null;

    /// <summary>页面切入可见时异步刷新轻量数据。</summary>
    Task OnShownAsync(CancellationToken ct = default) => Task.CompletedTask;
}
