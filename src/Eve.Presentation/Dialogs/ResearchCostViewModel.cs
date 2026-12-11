using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Queries;

namespace Eve.Presentation.Dialogs;

/// <summary>Display row for one blueprint/item research cost calculation.</summary>
public sealed class ResearchCostItemRow(int typeId, string name, ResearchCostRow row)
{
    /// <summary>Type ID.</summary>
    public int TypeId { get; } = typeId;

    /// <summary>Display name.</summary>
    public string Name { get; } = name;

    /// <summary>Activity label (copying / invention).</summary>
    public string ActivityText { get; } = row.Activity switch
    {
        "copying" => "拷贝 (Copying)",
        "invention" => "发明 (Invention)",
        _ => "—",
    };

    /// <summary>Formatted cost.</summary>
    public string CostText { get; } = row.Cost is > 0
        ? row.Cost.Value.ToString("N0", CultureInfo.InvariantCulture) + " ISK"
        : "—";

    /// <summary>Note or reason when cost is unavailable.</summary>
    public string NoteText { get; } = row.Reason ?? string.Empty;
}

/// <summary>ViewModel for <c>ResearchCostWindow</c> (研究/拷贝/发明成本计算).</summary>
public sealed partial class ResearchCostViewModel : ViewModelBase
{
    private readonly IResearchCostQuery? _query;
    private readonly IReadOnlyList<(int TypeId, string Name)> _targets;

    /// <summary>Optional close callback invoked by the host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the research cost ViewModel.</summary>
    /// <param name="query">Optional research cost query.</param>
    /// <param name="targets">Target type IDs and names to evaluate.</param>
    public ResearchCostViewModel(
        IResearchCostQuery? query = null,
        IReadOnlyList<(int TypeId, string Name)>? targets = null)
    {
        _query = query;
        _targets = targets ?? [];
    }

    /// <summary>Solar system ID text (empty = Jita default).</summary>
    [ObservableProperty]
    public partial string SolarSystemIdText { get; set; } = string.Empty;

    /// <summary>Computed research cost rows.</summary>
    public ObservableCollection<ResearchCostItemRow> Rows { get; } = [];

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    /// <summary>Computes research costs for the target items.</summary>
    [RelayCommand]
    public void Compute()
    {
        Rows.Clear();
        if (_query is null)
        {
            StatusText = "研究成本查询服务不可用。";
            return;
        }

        if (_targets.Count == 0)
        {
            StatusText = "未选择任何物品或蓝图。";
            return;
        }

        int? systemId = int.TryParse(SolarSystemIdText, NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed)
            ? parsed
            : null;

        var results = _query.Compute(_targets.Select(t => t.TypeId), systemId);
        for (var i = 0; i < _targets.Count && i < results.Count; i++)
        {
            Rows.Add(new ResearchCostItemRow(_targets[i].TypeId, _targets[i].Name, results[i]));
        }

        StatusText = $"已完成 {Rows.Count} 项研究/拷贝/发明成本估算";
    }

    /// <summary>Closes the dialog.</summary>
    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);
}
