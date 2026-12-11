using Avalonia.Controls;
using Eve.Presentation.Dialogs;
using Eve.Presentation.Pages;

namespace Eve.Desktop.Views.Pages.Query;

/// <summary>Embedded or modal all-items category browser pane.</summary>
public partial class AllItemsPane : UserControl
{
    /// <summary>Initializes a new instance of <see cref="AllItemsPane"/>.</summary>
    public AllItemsPane()
    {
        InitializeComponent();
    }

    /// <inheritdoc />
    protected override void OnDataContextChanged(EventArgs e)
    {
        base.OnDataContextChanged(e);
        if (DataContext is QueryPageViewModel qvm)
        {
            DataContext = new AllItemsViewModel(
                itemQuery: qvm.ItemQuery,
                onItemActivated: row => qvm.SelectSuggestCommand.Execute(
                    new QuerySuggestItem(row.TypeId, row.Name, row.GroupName)),
                scoringQuery: qvm.ScoringQuery,
                dialogs: qvm.Dialogs);
        }
    }
}
