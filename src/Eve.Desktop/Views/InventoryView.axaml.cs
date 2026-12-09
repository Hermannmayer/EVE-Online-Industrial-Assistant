using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Interactivity;
using Avalonia.Markup.Xaml;

namespace Eve.Desktop.Views;

/// <summary>库存页视图（v1 的 10 列 + 机库来源列）。</summary>
public partial class InventoryView : UserControl
{
    /// <summary>创建视图。</summary>
    public InventoryView()
    {
        AvaloniaXamlLoader.Load(this);

        // 双击复制单元格 / Ctrl+C 复制选中行（多选时按行拼成列）。
        // 放在 Load 之后，此时 Grid 已由 XAML 解析出来。
        Interaction.GridClipboard.Attach(this.FindControl<Avalonia.Controls.DataGrid>("Grid")!);

        // 首次显示时才查库，理由见 AssetView 的同名钩子。
        AttachedToVisualTree += (_, _) =>
            (DataContext as Eve.Presentation.Inventory.InventoryViewModel)?.EnsureLoaded();
    }

    /// <summary>Import the in-game inventory clipboard into the selected hangar.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// v1's primary way of filling the inventory. The parsing and the write live in
    /// IInventoryImportService; this only supplies the clipboard text.
    /// </remarks>
    private async void OnImportClick(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Inventory.InventoryViewModel viewModel)
        {
            return;
        }

        var clipboard = TopLevel.GetTopLevel(this)?.Clipboard;
        if (clipboard is null)
        {
            return;
        }

        // Avalonia 12 exposes this as TryGetTextAsync on an extension in
        // Avalonia.Input.Platform; there is no GetTextAsync on the interface.
        viewModel.ImportClipboard(await clipboard.TryGetTextAsync());
    }
    /// <summary>Edit the quantity of the selected inventory row.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    /// <remarks>
    /// v1 exposes this plus delete as a row context menu. v2 had the commands
    /// (IInventoryCommand.SetQuantity / RemoveItem) but no way to reach them.
    /// </remarks>
    private void OnEditQuantity(object? sender, RoutedEventArgs e)
    {
        if (DataContext is not Eve.Presentation.Inventory.InventoryViewModel viewModel
            || viewModel.ContextRow is not { } row)
        {
            return;
        }

        // No separate dialog: the toolbar already has an id/quantity entry pair, so reuse
        // it by filling the boxes and letting the user press 录入.
        viewModel.BeginQuantityEdit(row);
    }

    /// <summary>Delete every selected inventory row.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private void OnDeleteSelected(object? sender, RoutedEventArgs e)
    {
        if (DataContext is Eve.Presentation.Inventory.InventoryViewModel viewModel)
        {
            viewModel.DeleteSelected();
        }
    }

    /// <summary>Copy the selected item names to the clipboard.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private void OnCopyNames(object? sender, RoutedEventArgs e)
    {
        if (DataContext is Eve.Presentation.Inventory.InventoryViewModel viewModel
            && TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard)
        {
            var text = viewModel.SelectedNamesText();
            if (text.Length > 0)
            {
                _ = clipboard.SetTextAsync(text);
            }
        }
    }
    /// <summary>Keep the view model's selection in sync with the grid.</summary>
    /// <param name="sender">Event source.</param>
    /// <param name="e">Event args.</param>
    private void OnGridSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        if (sender is not DataGrid grid
            || DataContext is not Eve.Presentation.Inventory.InventoryViewModel viewModel)
        {
            return;
        }

        var selected = grid.SelectedItems
            .OfType<Eve.Presentation.Inventory.InventoryRowViewModel>()
            .ToList();

        viewModel.SelectedRows = selected;
        viewModel.ContextRow = selected.Count > 0 ? selected[0] : null;
    }}
