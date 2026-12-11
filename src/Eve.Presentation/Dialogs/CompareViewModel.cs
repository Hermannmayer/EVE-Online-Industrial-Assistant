using System.Collections.ObjectModel;
using System.Globalization;
using System.Text;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>CompareWindow</c> (批量物品对比弹窗).</summary>
public sealed partial class CompareViewModel : ViewModelBase
{
    /// <summary>Optional close callback.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Raised when view should copy text to clipboard.</summary>
    public event Action<string>? CopyRequested;

    /// <summary>Creates a comparison dialog for the selected rows.</summary>
    public CompareViewModel(IReadOnlyList<AllItemRow> rows)
    {
        ArgumentNullException.ThrowIfNull(rows);
        foreach (var row in rows)
        {
            Rows.Add(row);
        }

        SelectedRow = Rows.FirstOrDefault();
    }

    /// <summary>Compared rows.</summary>
    public ObservableCollection<AllItemRow> Rows { get; } = [];

    /// <summary>Selected row for TSV copy.</summary>
    [ObservableProperty]
    public partial AllItemRow? SelectedRow { get; set; }

    /// <summary>Status text.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    [RelayCommand]
    private void CopySelectedTsv()
    {
        if (SelectedRow is null)
        {
            StatusText = "请先选中一行";
            return;
        }

        var tsv = string.Join('\t',
            SelectedRow.TypeId.ToString(CultureInfo.InvariantCulture),
            SelectedRow.Name,
            SelectedRow.GroupName,
            SelectedRow.ScoreText,
            SelectedRow.ProfitPerRunText,
            SelectedRow.MarginText,
            SelectedRow.IskPerHourText,
            SelectedRow.VolumeText);
        CopyRequested?.Invoke(tsv);
        StatusText = $"已复制 TSV：{SelectedRow.Name}";
    }

    [RelayCommand]
    private void CopyAllCsv()
    {
        var sb = new StringBuilder();
        sb.AppendLine("TypeId,Name,Group,Score,ProfitPerRun,Margin,IskPerHour,Volume");
        foreach (var r in Rows)
        {
            sb.Append(r.TypeId.ToString(CultureInfo.InvariantCulture)).Append(',')
              .Append(CsvEscape(r.Name)).Append(',')
              .Append(CsvEscape(r.GroupName)).Append(',')
              .Append(CsvEscape(r.ScoreText)).Append(',')
              .Append(CsvEscape(r.ProfitPerRunText)).Append(',')
              .Append(CsvEscape(r.MarginText)).Append(',')
              .Append(CsvEscape(r.IskPerHourText)).Append(',')
              .Append(CsvEscape(r.VolumeText)).AppendLine();
        }

        CopyRequested?.Invoke(sb.ToString());
        StatusText = $"已复制全表 {Rows.Count} 行为 CSV";
    }

    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);

    private static string CsvEscape(string? value)
    {
        var s = value ?? string.Empty;
        return s.Contains(',', StringComparison.Ordinal) || s.Contains('"', StringComparison.Ordinal)
            ? $"\"{s.Replace("\"", "\"\"", StringComparison.Ordinal)}\""
            : s;
    }
}
