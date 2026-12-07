using Avalonia;
using Avalonia.Controls;
using Avalonia.Input;
using Avalonia.Input.Platform;

namespace Eve.Desktop.Interaction;

/// <summary>表格的通用交互：双击复制单元格、Ctrl+C 复制选区。</summary>
/// <remarks>
/// <para>
/// 放在 Desktop 层而不是视图里挨个写：四个功能页都要这个行为，
/// 各写一份必然出现「这页能复制那页不能」的不一致。
/// </para>
/// <para>
/// 设计取舍：**复制失败静默**。剪贴板被别的进程锁住是浏览器/输入法的常见问题，
/// 弹窗告诉用户「复制失败」没有任何可执行的补救动作，反而打断操作。
/// </para>
/// </remarks>
public static class GridClipboard
{
    /// <summary>给表格挂上双击复制与 Ctrl+C。</summary>
    /// <param name="grid">目标表格。</param>
    /// <remarks>副作用：注册事件处理器。</remarks>
    public static void Attach(DataGrid grid)
    {
        ArgumentNullException.ThrowIfNull(grid);

        grid.DoubleTapped += OnDoubleTapped;
        grid.KeyDown += OnKeyDown;
    }

    private static async void OnDoubleTapped(object? sender, TappedEventArgs e)
    {
        if (sender is not DataGrid grid)
        {
            return;
        }

        var text = FormatCell(grid, grid.CurrentColumn, grid.SelectedItem);
        if (text is not null)
        {
            await TrySetTextAsync(grid, text);
        }
    }

    private static async void OnKeyDown(object? sender, KeyEventArgs e)
    {
        if (sender is not DataGrid grid)
        {
            return;
        }

        if (e.Key != Key.C || !e.KeyModifiers.HasFlag(KeyModifiers.Control))
        {
            return;
        }

        // 实测结论先写在这里：**DataGrid 自带的整行复制会先跑**（它在隧道阶段处理，
        // 早于本方法的冒泡阶段）。所以按 Ctrl+C 拿到的其实是「制表符分隔的整行」，
        // 不是这里拼的「当前列值」。
        //
        // 这与本方法并存并不冲突：自带行为粘进表格软件正好是一行多列，比一列值更有用。
        // 本方法只在**自带行为没接手**的情况下兜底（例如当前列取不到内容），
        // 因此不要试图用 Handled 抢在它前面 —— 抢了反而会把更好用的整行复制弄丢。
        var lines = new List<string>();
        foreach (var item in grid.SelectedItems)
        {
            var value = FormatCell(grid, grid.CurrentColumn, item);
            if (value is not null)
            {
                lines.Add(value);
            }
        }

        if (lines.Count == 0)
        {
            return;
        }

        e.Handled = true;
        await TrySetTextAsync(grid, string.Join(Environment.NewLine, lines));
    }

    /// <summary>取某行在某列上的显示文本。</summary>
    /// <param name="grid">表格。</param>
    /// <param name="column">目标列，可为 null。</param>
    /// <param name="item">行数据。</param>
    /// <returns>显示文本；取不到返回 null。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    private static string? FormatCell(DataGrid grid, DataGridColumn? column, object? item)
    {
        if (column is null || item is null)
        {
            return null;
        }

        var content = column.GetCellContent(item);
        if (content is TextBlock textBlock)
        {
            return string.IsNullOrWhiteSpace(textBlock.Text) ? null : textBlock.Text;
        }

        if (content is ContentControl { Content: string text })
        {
            return string.IsNullOrWhiteSpace(text) ? null : text;
        }

        return null;
    }

    private static async Task TrySetTextAsync(Visual owner, string text)
    {
        // 注意：IClipboard 本身没有 SetTextAsync，那是 Avalonia.Input.Platform 的
        // ClipboardExtensions 提供的扩展方法 —— 必须保留那个 using，
        // 否则会报「IClipboard 未包含 SetTextAsync 的定义」。
        var clipboard = TopLevel.GetTopLevel(owner)?.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        try
        {
            await clipboard.SetTextAsync(text);
        }
        catch (InvalidOperationException)
        {
            // 剪贴板被别的进程占用：静默失败，理由见类注释。
        }
    }
}
