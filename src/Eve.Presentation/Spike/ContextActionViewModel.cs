using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Spike;

/// <summary>右键菜单是数据：标题与可用性由 VM 决定，视图只负责渲染（架构文档 §4.4）。</summary>
public sealed class ContextActionViewModel
{
    public ContextActionViewModel(string header, IRelayCommand command)
    {
        Header = header;
        Command = command;
    }

    public string Header { get; }

    public IRelayCommand Command { get; }
}
