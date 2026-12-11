using Avalonia.Controls;
using Eve.Presentation.Dialogs;

namespace Eve.Desktop.Dialogs;

/// <summary>评分参数设置弹窗。</summary>
public partial class ScoreParamsWindow : Window
{
    /// <summary>创建弹窗。</summary>
    public ScoreParamsWindow()
    {
        InitializeComponent();
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is ScoreParamsViewModel vm)
        {
            vm.RequestClose = result => Close(result);
        }
    }
}
