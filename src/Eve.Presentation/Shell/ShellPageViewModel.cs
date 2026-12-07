namespace Eve.Presentation.Shell;

/// <summary>占位页：只有标题、说明与环境自检，P4 起逐页替换。</summary>
public sealed class ShellPageViewModel : ViewModelBase
{
    public ShellPageViewModel(string title, string hint, IReadOnlyList<string> environmentLines)
    {
        Title = title;
        Hint = hint;
        EnvironmentLines = environmentLines;
    }

    public string Title { get; }

    public string Hint { get; }

    public IReadOnlyList<string> EnvironmentLines { get; }
}
