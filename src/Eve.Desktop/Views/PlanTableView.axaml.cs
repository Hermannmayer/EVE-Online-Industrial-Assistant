using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>工业计划页视图（20 列）。</summary>
public partial class PlanTableView : UserControl
{
    /// <summary>创建视图。</summary>
    public PlanTableView() => AvaloniaXamlLoader.Load(this);
}
