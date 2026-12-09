using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;
using Eve.Presentation.Blueprints;

namespace Eve.Desktop.Views;

/// <summary>蓝图库页视图（v1 的 14 列 + 机库来源列）。</summary>
public partial class BlueprintLibraryView : UserControl
{
    /// <summary>创建视图。</summary>
    public BlueprintLibraryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 首次显示时才查库：构造期查库会让启动串行跑完所有页面。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Blueprints.BlueprintLibraryViewModel)?.EnsureLoaded();

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        this.FindControl<Button>("PasteImportButton")!.Click += OnPasteImport;

        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);
    }

    /// <summary>Import blueprints copied from the game's blueprint list.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// Reads the clipboard, joins it to what the hangar already holds, and shows the review
    /// dialog. Nothing is written until the user confirms: a full sync deletes every stored
    /// blueprint the paste does not cover, so applying it silently would be destructive.
    /// </remarks>
    private async void OnPasteImport(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not BlueprintLibraryViewModel viewModel
            || viewModel.PasteQuery is null
            || TopLevel.GetTopLevel(this) is not Window owner)
        {
            return;
        }

        var clipboard = owner.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        // Avalonia 12 renamed this to TryGetTextAsync; there is no GetTextAsync on the
        // interface, and the extension lives in Avalonia.Input.Platform.
        var text = await clipboard.TryGetTextAsync();
        if (string.IsNullOrWhiteSpace(text))
        {
            return;
        }

        var plan = viewModel.PasteQuery.BuildReview(text, viewModel.SelectedHangarId);
        if (plan.Groups.Count == 0)
        {
            return;
        }

        var rows = plan.Groups.Select(group => new BlueprintReviewRowViewModel(
            group.BlueprintTypeId,
            group.Name,
            group.IsBpo,
            group.MeLevel,
            group.TeLevel,
            group.ClipRuns,
            group.Existing,
            plan.OccupiedRowIds));

        var dialog = new BlueprintReviewWindow
        {
            DataContext = new BlueprintReviewViewModel(
                viewModel.SelectedHangarId, rows, viewModel.SyncCommand, viewModel.Reload),
        };

        await dialog.ShowDialog(owner);
    }}
