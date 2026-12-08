using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>AI 对话页视图。</summary>
public partial class ChatView : UserControl
{
    /// <summary>创建视图。</summary>
    public ChatView() => AvaloniaXamlLoader.Load(this);
}
