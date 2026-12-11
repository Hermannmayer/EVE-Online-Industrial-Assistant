using System.Globalization;
using Avalonia.Controls;
using Avalonia.Input.Platform;
using Eve.Desktop.Platform;
using Eve.Presentation.Procurement;

namespace Eve.Desktop.Dialogs;

/// <summary>Independent pinnable floating window for <see cref="ProcurementViewModel"/>.</summary>
public partial class ProcurementWindow : Window
{
    /// <summary>Initializes a new instance of <see cref="ProcurementWindow"/>.</summary>
    public ProcurementWindow()
    {
        InitializeComponent();
        WindowPinHelper.AttachPinReassertion(this, () => PinCheckBox.IsChecked == true);
        PinCheckBox.IsCheckedChanged += (_, _) => WindowPinHelper.ApplyPin(this, PinCheckBox.IsChecked == true);

        CopyMultibuyButton.Click += async (_, _) =>
        {
            if (DataContext is not ProcurementViewModel vm || TopLevel.GetTopLevel(this)?.Clipboard is not { } cb)
            {
                return;
            }

            var lines = vm.ToBuy
                .Where(r => r.ToBuy > 0)
                .Select(r => $"{r.Name}* {r.ToBuy.ToString("F0", CultureInfo.InvariantCulture)}");
            var payload = string.Join(Environment.NewLine, lines);
            if (!string.IsNullOrEmpty(payload))
            {
                await cb.SetTextAsync(payload);
                vm.StatusText = $"已复制 {vm.ToBuy.Count} 项采购清单（EVE 多重购买格式）";
            }
        };

        CloseButton.Click += (_, _) => Close(true);
        Opened += (_, _) =>
        {
            if (DataContext is ProcurementViewModel vm)
            {
                vm.EnsureLoaded();
            }
        };
    }
}
