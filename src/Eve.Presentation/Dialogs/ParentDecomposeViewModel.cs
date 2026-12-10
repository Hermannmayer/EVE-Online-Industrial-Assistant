using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;

namespace Eve.Presentation.Dialogs;

/// <summary>One component that could become a child plan.</summary>
public sealed partial class DecomposeChildRowViewModel : ViewModelBase
{
    /// <summary>Create a row.</summary>
    /// <param name="child">Preview entry.</param>
    public DecomposeChildRowViewModel(DecomposeChildPreview child)
    {
        ArgumentNullException.ThrowIfNull(child);
        Child = child;
        IsSelected = child.HasBlueprint && child.Runs > 0;
    }

    /// <summary>The preview entry.</summary>
    public DecomposeChildPreview Child { get; }

    /// <summary>Component name.</summary>
    public string Name => Child.Name;

    /// <summary>How many units the parent needs.</summary>
    public string NeededText => Child.NeededQuantity.ToString("N0", CultureInfo.CurrentCulture);

    /// <summary>Runs the child plan would use.</summary>
    public string RunsText => Child.HasBlueprint
        ? Child.Runs.ToString("N0", CultureInfo.CurrentCulture)
        : "—";

    /// <summary>Why this row cannot be built, or empty when it can.</summary>
    public string CannotReason => Child.HasBlueprint ? string.Empty : "没有配方，只能外购";

    /// <summary>Whether the row can be built at all.</summary>
    public bool CanBuild => Child.HasBlueprint && Child.Runs > 0;

    /// <summary>Whether the user wants this component built.</summary>
    [ObservableProperty]
    public partial bool IsSelected { get; set; }
}

/// <summary>The parent-decomposition dialog.</summary>
/// <remarks>
/// <para>
/// Shows what would be created before anything is written -- the write path inserts one row
/// per child, and undoing that is manual work. The numbers come from
/// <see cref="IPlanDecomposePreviewQuery"/>, the same query the command uses, so what is shown
/// is what gets created.
/// </para>
/// <para>
/// Rows without a recipe stay visible but unticked rather than being hidden: a component that
/// silently disappeared from the list would look like the tool forgot about it, and the user
/// would not know whether it still has to be bought.
/// </para>
/// </remarks>
public sealed partial class ParentDecomposeViewModel : ViewModelBase
{
    private readonly IPlanDecomposePreviewQuery? _preview;
    private readonly IPlanDecomposeCommand? _command;

    /// <summary>Create the model.</summary>
    /// <param name="parentPlanId">Plan being decomposed.</param>
    /// <param name="preview">Preview query.</param>
    /// <param name="command">Write command.</param>
    public ParentDecomposeViewModel(
        long parentPlanId,
        IPlanDecomposePreviewQuery? preview,
        IPlanDecomposeCommand? command)
    {
        _preview = preview;
        _command = command;
        ParentPlanId = parentPlanId;
        Load();
    }

    /// <summary>Candidate components.</summary>
    public ObservableCollection<DecomposeChildRowViewModel> Children { get; } = [];

    /// <summary>Explanations the preview produced.</summary>
    public ObservableCollection<string> Notes { get; } = [];

    /// <summary>The plan being decomposed.</summary>
    public long ParentPlanId { get; }

    /// <summary>Parent product name.</summary>
    [ObservableProperty]
    public partial string ParentName { get; set; } = string.Empty;

    /// <summary>What confirming would do.</summary>
    [ObservableProperty]
    public partial string SummaryText { get; set; } = string.Empty;

    /// <summary>Result of the last attempt.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Whether any ticked row can be built.</summary>
    public bool CanDecompose => _command is not null && Children.Any(row => row.IsSelected && row.CanBuild);

    /// <summary>Load the preview again.</summary>
    [RelayCommand]
    public void Reload()
    {
        Children.Clear();
        Notes.Clear();
        Load();
    }

    private void Load()
    {
        if (_preview is null)
        {
            StatusText = "拆解不可用：数据库未就绪。";
            return;
        }

        try
        {
            var preview = _preview.Preview(ParentPlanId);
            ParentName = preview.ParentName;

            foreach (var child in preview.Children)
            {
                var row = new DecomposeChildRowViewModel(child);
                row.PropertyChanged += (_, args) =>
                {
                    if (args.PropertyName == nameof(DecomposeChildRowViewModel.IsSelected))
                    {
                        RefreshSummary();
                    }
                };
                Children.Add(row);
            }

            foreach (var note in preview.Notes)
            {
                Notes.Add(note);
            }

            RefreshSummary();
        }
        catch (InvalidOperationException ex)
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    /// <summary>Recompute the summary line from the current ticks.</summary>
    public void RefreshSummary()
    {
        var selected = Children.Where(row => row.IsSelected && row.CanBuild).ToList();
        SummaryText = selected.Count == 0
            ? "未勾选任何可自制的组件。"
            : $"将生成 {selected.Count} 条子计划，合计 {selected.Sum(row => row.Child.Runs):N0} 轮";
    }

    /// <summary>Write the selected children.</summary>
    /// <returns>Number of plans created.</returns>
    public int Decompose()
    {
        if (_command is null)
        {
            StatusText = "拆解不可用：数据库未就绪。";
            return 0;
        }

        var chosen = Children
            .Where(row => row.IsSelected && row.CanBuild)
            .Select(row => row.Child.MaterialTypeId)
            .ToList();

        if (chosen.Count == 0)
        {
            StatusText = "先勾选要自制的组件。";
            return 0;
        }

        var result = _command.Decompose(ParentPlanId, chosen);
        StatusText = result.Message;

        if (result.Ok)
        {
            // 拆解成功后这些组件已经是子计划，旧的勾选状态不再有意义。
            foreach (var row in Children)
            {
                row.IsSelected = false;
            }

            RefreshSummary();
        }

        return result.CreatedPlanIds.Count;
    }
}
