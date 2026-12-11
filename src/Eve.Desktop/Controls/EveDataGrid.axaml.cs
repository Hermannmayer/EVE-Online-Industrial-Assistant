using System.Collections;
using System.Windows.Input;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Controls.Templates;
using Avalonia.Data;
using Avalonia.Input;
using Avalonia.Interactivity;
using Avalonia.Layout;
using Avalonia.Markup.Xaml;
using Avalonia.Media;
using Avalonia.VisualTree;
using Eve.Application.Settings;
using Eve.Presentation.Tables;

namespace Eve.Desktop.Controls;

/// <summary>Reusable declarative data grid: columns, layout persistence, row and header context menus.</summary>
public partial class EveDataGrid : UserControl
{
    /// <summary>Key used to persist the column layout.</summary>
    public static readonly StyledProperty<string?> TableIdProperty =
        AvaloniaProperty.Register<EveDataGrid, string?>(nameof(TableId));

    /// <summary>Declarative column list.</summary>
    public static readonly StyledProperty<IReadOnlyList<EveGridColumnSpec>?> ColumnsProperty =
        AvaloniaProperty.Register<EveDataGrid, IReadOnlyList<EveGridColumnSpec>?>(nameof(Columns));

    /// <summary>Row source.</summary>
    public static readonly StyledProperty<IEnumerable?> ItemsSourceProperty =
        AvaloniaProperty.Register<EveDataGrid, IEnumerable?>(nameof(ItemsSource));

    /// <summary>Selected row.</summary>
    public static readonly StyledProperty<object?> SelectedItemProperty =
        AvaloniaProperty.Register<EveDataGrid, object?>(nameof(SelectedItem), defaultBindingMode: BindingMode.TwoWay);

    /// <summary>Selected rows (kept in sync for Ctrl/Shift multi-select).</summary>
    public static readonly StyledProperty<IList?> SelectedItemsProperty =
        AvaloniaProperty.Register<EveDataGrid, IList?>(nameof(SelectedItems));

    /// <summary>Row context menu entries.</summary>
    public static readonly StyledProperty<IReadOnlyList<EveContextMenuItem>?> RowContextMenuItemsProperty =
        AvaloniaProperty.Register<EveDataGrid, IReadOnlyList<EveContextMenuItem>?>(nameof(RowContextMenuItems));

    /// <summary>Command run on row double click.</summary>
    public static readonly StyledProperty<ICommand?> RowDoubleClickCommandProperty =
        AvaloniaProperty.Register<EveDataGrid, ICommand?>(nameof(RowDoubleClickCommand));

    /// <summary>Layout persistence store.</summary>
    public static readonly StyledProperty<ITableLayoutStore?> LayoutStoreProperty =
        AvaloniaProperty.Register<EveDataGrid, ITableLayoutStore?>(nameof(LayoutStore));

    private bool _syncingSelection;

    /// <summary>Creates the control.</summary>
    public EveDataGrid()
    {
        InitializeComponent();

        InnerGrid.SelectionChanged += OnSelectionChanged;
        InnerGrid.DoubleTapped += OnDoubleTapped;
        InnerGrid.ColumnReordered += (_, _) => SaveLayout();
        InnerGrid.AddHandler(PointerPressedEvent, OnPointerPressed, RoutingStrategies.Tunnel);
        DetachedFromVisualTree += (_, _) => SaveLayout();
    }

    /// <summary>Gets or sets the persistence key.</summary>
    public string? TableId
    {
        get => GetValue(TableIdProperty);
        set => SetValue(TableIdProperty, value);
    }

    /// <summary>Gets or sets the column specs.</summary>
    public IReadOnlyList<EveGridColumnSpec>? Columns
    {
        get => GetValue(ColumnsProperty);
        set => SetValue(ColumnsProperty, value);
    }

    /// <summary>Gets or sets the row source.</summary>
    public IEnumerable? ItemsSource
    {
        get => GetValue(ItemsSourceProperty);
        set => SetValue(ItemsSourceProperty, value);
    }

    /// <summary>Gets or sets the selected row.</summary>
    public object? SelectedItem
    {
        get => GetValue(SelectedItemProperty);
        set => SetValue(SelectedItemProperty, value);
    }

    /// <summary>Gets or sets the selected rows.</summary>
    public IList? SelectedItems
    {
        get => GetValue(SelectedItemsProperty);
        set => SetValue(SelectedItemsProperty, value);
    }

    /// <summary>Gets or sets the row context menu entries.</summary>
    public IReadOnlyList<EveContextMenuItem>? RowContextMenuItems
    {
        get => GetValue(RowContextMenuItemsProperty);
        set => SetValue(RowContextMenuItemsProperty, value);
    }

    /// <summary>Gets or sets the double click command.</summary>
    public ICommand? RowDoubleClickCommand
    {
        get => GetValue(RowDoubleClickCommandProperty);
        set => SetValue(RowDoubleClickCommandProperty, value);
    }

    /// <summary>Gets or sets the layout store.</summary>
    public ITableLayoutStore? LayoutStore
    {
        get => GetValue(LayoutStoreProperty);
        set => SetValue(LayoutStoreProperty, value);
    }

    /// <inheritdoc />
    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);

        if (change.Property == ColumnsProperty || change.Property == LayoutStoreProperty || change.Property == TableIdProperty)
        {
            BuildColumns(applyLayout: true);
        }
        else if (change.Property == ItemsSourceProperty)
        {
            InnerGrid.ItemsSource = ItemsSource;
        }
        else if (change.Property == SelectedItemProperty && !_syncingSelection)
        {
            InnerGrid.SelectedItem = SelectedItem;
        }
    }

    private static DataGridLength ToLength(EveGridColumnSpec spec, double? widthOverride = null) => spec.WidthMode switch
    {
        EveColumnWidthMode.Star => new DataGridLength(spec.Width, DataGridLengthUnitType.Star),
        EveColumnWidthMode.Auto => DataGridLength.Auto,
        _ => new DataGridLength(widthOverride ?? spec.Width),
    };

    private void BuildColumns(bool applyLayout)
    {
        InnerGrid.Columns.Clear();
        var specs = Columns;
        if (specs is null)
        {
            return;
        }

        foreach (var spec in specs)
        {
            var sortPath = spec.SortMemberPath ?? (spec.IsNumeric ? spec.BindingPath : null);
            DataGridColumn column;

            if (spec.Kind == EveColumnKind.TypeIcon)
            {
                var bindingPath = spec.BindingPath;
                column = new DataGridTemplateColumn
                {
                    Header = spec.Header,
                    Tag = spec.Key,
                    Width = ToLength(spec),
                    IsReadOnly = spec.IsReadOnly,
                    CanUserSort = spec.CanUserSort,
                    IsVisible = spec.DefaultVisible,
                    SortMemberPath = sortPath,
                    CellTemplate = new FuncDataTemplate<object>((_, _) =>
                    {
                        var icon = new TypeIcon
                        {
                            Width = 24,
                            Height = 24,
                            HorizontalAlignment = HorizontalAlignment.Center,
                            VerticalAlignment = VerticalAlignment.Center,
                        };
                        icon.Bind(TypeIcon.TypeIdProperty, new Binding(bindingPath));
                        return icon;
                    }),
                };
            }
            else if (spec.Kind == EveColumnKind.ActionButton)
            {
                var bindingPath = spec.BindingPath;
                var commandPath = spec.ActionCommandPath;
                var visiblePath = spec.ActionVisiblePath;
                column = new DataGridTemplateColumn
                {
                    Header = spec.Header,
                    Tag = spec.Key,
                    Width = ToLength(spec),
                    IsReadOnly = spec.IsReadOnly,
                    CanUserSort = spec.CanUserSort,
                    IsVisible = spec.DefaultVisible,
                    SortMemberPath = sortPath,
                    CellTemplate = new FuncDataTemplate<object>((_, _) =>
                    {
                        var btn = new Button
                        {
                            Padding = new Thickness(8, 2),
                            FontSize = 11.5,
                            HorizontalAlignment = HorizontalAlignment.Center,
                            VerticalAlignment = VerticalAlignment.Center,
                        };
                        btn.Bind(ContentControl.ContentProperty, new Binding(bindingPath));
                        if (!string.IsNullOrWhiteSpace(commandPath))
                        {
                            btn.Bind(Button.CommandProperty, new Binding(commandPath));
                        }

                        if (!string.IsNullOrWhiteSpace(visiblePath))
                        {
                            btn.Bind(Visual.IsVisibleProperty, new Binding(visiblePath));
                        }

                        btn.Bind(TemplatedControl.ForegroundProperty, this.GetResourceObservable("EveAccentOrange"));
                        btn.Bind(TemplatedControl.BorderBrushProperty, this.GetResourceObservable("EveAccentOrange"));
                        return btn;
                    }),
                };
            }
            else
            {
                var textColumn = new DataGridTextColumn
                {
                    Header = spec.Header,
                    Tag = spec.Key,
                    Binding = new Binding(spec.BindingPath),
                    Width = ToLength(spec),
                    IsReadOnly = spec.IsReadOnly,
                    CanUserSort = spec.CanUserSort,
                    IsVisible = spec.DefaultVisible,
                    // Numeric columns must sort by the underlying value, never the formatted text.
                    SortMemberPath = sortPath,
                };

                if (spec.Align == EveColumnAlign.Right)
                {
                    textColumn.CellStyleClasses.Add("right");
                }
                else if (spec.Align == EveColumnAlign.Center)
                {
                    textColumn.CellStyleClasses.Add("center");
                }

                if (spec.ForegroundResourceKey is { } key)
                {
                    textColumn.Bind(DataGridTextColumn.ForegroundProperty, this.GetResourceObservable(key));
                }

                column = textColumn;
            }

            if (spec.MaxWidth is { } max)
            {
                column.MaxWidth = max;
            }

            InnerGrid.Columns.Add(column);
        }

        if (applyLayout)
        {
            ApplyLayout();
        }
    }

    private void ApplyLayout()
    {
        if (LayoutStore is null || string.IsNullOrWhiteSpace(TableId) || Columns is null)
        {
            return;
        }

        var snapshot = LayoutStore.Load(TableId);
        if (snapshot is null)
        {
            return;
        }

        foreach (var saved in snapshot.Columns)
        {
            var spec = Columns.FirstOrDefault(s => s.Key == saved.Key);
            var column = InnerGrid.Columns.FirstOrDefault(c => Equals(c.Tag, saved.Key));
            if (spec is null || column is null)
            {
                continue;
            }

            column.IsVisible = saved.IsVisible;
            if (saved.Width > 0 && spec.WidthMode == EveColumnWidthMode.Pixel)
            {
                column.Width = new DataGridLength(saved.Width);
            }
        }
    }

    private void SaveLayout()
    {
        if (LayoutStore is null || string.IsNullOrWhiteSpace(TableId) || InnerGrid.Columns.Count == 0)
        {
            return;
        }

        var columns = InnerGrid.Columns
            .OrderBy(c => c.DisplayIndex)
            .Select(c => new Eve.Application.Settings.TableColumnSnapshot(
                c.Tag as string ?? string.Empty,
                c.Header?.ToString() ?? string.Empty,
                c.ActualWidth,
                c.DisplayIndex,
                c.IsVisible))
            .ToList();
        LayoutStore.Save(TableId, new TableLayoutSnapshot(columns, []));
    }

    private void OnSelectionChanged(object? sender, SelectionChangedEventArgs e)
    {
        _syncingSelection = true;
        try
        {
            SelectedItem = InnerGrid.SelectedItem;

            if (SelectedItems is { } target)
            {
                target.Clear();
                foreach (var item in InnerGrid.SelectedItems)
                {
                    target.Add(item);
                }
            }
        }
        finally
        {
            _syncingSelection = false;
        }
    }

    private void OnDoubleTapped(object? sender, TappedEventArgs e)
    {
        if (InnerGrid.SelectedItem is { } item && RowDoubleClickCommand is { } command && command.CanExecute(item))
        {
            command.Execute(item);
        }
    }

    private void OnPointerPressed(object? sender, PointerPressedEventArgs e)
    {
        if (!e.GetCurrentPoint(InnerGrid).Properties.IsRightButtonPressed || e.Source is not Visual source)
        {
            return;
        }

        if (source.FindAncestorOfType<DataGridColumnHeader>(includeSelf: true) is not null)
        {
            ShowHeaderMenu(this);
            e.Handled = true;
            return;
        }

        var row = source.FindAncestorOfType<DataGridRow>(includeSelf: true);
        if (row is null || RowContextMenuItems is not { Count: > 0 } items)
        {
            return;
        }

        // Right click selects the row first, unless it is already part of a multi-selection.
        if (!InnerGrid.SelectedItems.Contains(row.DataContext))
        {
            InnerGrid.SelectedItem = row.DataContext;
        }

        ShowRowMenu(row, items);
        e.Handled = true;
    }

    private void ShowRowMenu(Control anchor, IReadOnlyList<EveContextMenuItem> items)
    {
        var selectedCount = InnerGrid.SelectedItems.Count;
        var menu = new ContextMenu();

        foreach (var item in items)
        {
            menu.Items.Add(BuildMenuItem(item, selectedCount));
        }

        menu.Open(anchor);
    }

    private object BuildMenuItem(EveContextMenuItem item, int selectedCount)
    {
        if (item.IsSeparator)
        {
            return new Separator();
        }

        var entry = new MenuItem
        {
            Header = item.Header,
            Command = item.Command,
            CommandParameter = item.CommandParameter ?? InnerGrid.SelectedItem,
            IsEnabled = (!item.RequiresSelection || selectedCount > 0)
                && (item.SupportsMultiSelect || selectedCount <= 1),
        };

        if (item.IsDestructive)
        {
            entry.Bind(TemplatedControl.ForegroundProperty, this.GetResourceObservable("EveAccentRed"));
        }

        if (item.Children is { Count: > 0 } children)
        {
            foreach (var child in children)
            {
                entry.Items.Add(BuildMenuItem(child, selectedCount));
            }
        }

        return entry;
    }

    private void ShowHeaderMenu(Control anchor)
    {
        var menu = new ContextMenu();

        foreach (var column in InnerGrid.Columns)
        {
            var target = column;
            var entry = new MenuItem
            {
                Header = target.Header?.ToString(),
                ToggleType = MenuItemToggleType.CheckBox,
                IsChecked = target.IsVisible,
            };
            entry.Click += (_, _) =>
            {
                target.IsVisible = !target.IsVisible;
                SaveLayout();
            };
            menu.Items.Add(entry);
        }

        menu.Items.Add(new Separator());
        var reset = new MenuItem { Header = "重置列宽" };
        reset.Click += (_, _) =>
        {
            BuildColumns(applyLayout: false);
            SaveLayout();
        };
        menu.Items.Add(reset);

        menu.Open(anchor);
    }

    /// <summary>跨 Reset / 刷新保留选中行（按主键）与垂直滚动位置。</summary>
    public void PreserveScrollAndSelection(Action refreshAction, Func<object, object?> keySelector)
    {
        ArgumentNullException.ThrowIfNull(refreshAction);
        ArgumentNullException.ThrowIfNull(keySelector);

        var scrollViewer = InnerGrid.FindDescendantOfType<ScrollViewer>();
        var savedOffset = scrollViewer?.Offset ?? default;

        var selectedKeys = new HashSet<object?>();
        foreach (var item in InnerGrid.SelectedItems)
        {
            if (item is not null)
            {
                selectedKeys.Add(keySelector(item));
            }
        }

        refreshAction();

        if (selectedKeys.Count > 0 && ItemsSource is { } source)
        {
            _syncingSelection = true;
            try
            {
                InnerGrid.SelectedItems.Clear();
                foreach (var row in source)
                {
                    if (row is not null && selectedKeys.Contains(keySelector(row)))
                    {
                        InnerGrid.SelectedItems.Add(row);
                    }
                }
            }
            finally
            {
                _syncingSelection = false;
            }
        }

        if (scrollViewer is not null)
        {
            scrollViewer.Offset = savedOffset;
        }
    }
}
