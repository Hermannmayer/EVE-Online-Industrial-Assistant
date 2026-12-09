using Avalonia.Controls;

namespace Eve.Desktop.Views;

/// <summary>Asks for a material and time efficiency pair.</summary>
/// <remarks>
/// Caps live here rather than only in the command: ME above 10 and TE above 20 are not
/// reachable in game, and letting them be typed produces blueprints whose costs are lower
/// than reality.
/// </remarks>
public partial class LevelInputWindow : Window
{
    /// <summary>Create the dialog.</summary>
    public LevelInputWindow()
    {
        InitializeComponent();
        this.FindControl<Button>("OkButton")!.Click += (_, _) =>
        {
            var me = (int)(this.FindControl<NumericUpDown>("MeBox")!.Value ?? 0);
            var te = (int)(this.FindControl<NumericUpDown>("TeBox")!.Value ?? 0);
            Close((me, te));
        };

        this.FindControl<Button>("CancelButton")!.Click += (_, _) => Close(null);
    }
}
