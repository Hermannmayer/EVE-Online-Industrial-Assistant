using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Media.Imaging;
using Avalonia.Threading;
using Eve.Application.Icons;

namespace Eve.Desktop.Controls;

/// <summary>Shows a type's icon, downloading it into the cache the first time it is needed.</summary>
/// <remarks>
/// <para>
/// A control rather than a converter because loading is asynchronous and a converter cannot
/// notify the binding when the bitmap finally arrives. A control rather than a property on
/// the row view model because Presentation must not reference Avalonia.
/// </para>
/// <para>
/// Icons are cosmetic: any failure just leaves the space empty.
/// </para>
/// </remarks>
public sealed class TypeIcon : ContentControl
{
    /// <summary>EVE type id whose icon to show.</summary>
    public static readonly StyledProperty<int> TypeIdProperty =
        AvaloniaProperty.Register<TypeIcon, int>(nameof(TypeId));

    /// <summary>Which image variant to request.</summary>
    public static readonly StyledProperty<IconKind> KindProperty =
        AvaloniaProperty.Register<TypeIcon, IconKind>(nameof(Kind));

    /// <summary>Icon source; assigned once at startup.</summary>
    /// <remarks>
    /// Static because the view layer has no dependency-injection scope of its own and this is
    /// a leaf cosmetic helper. Set it before the first window opens.
    /// </remarks>
    public static IIconCacheService? Cache { get; set; }

    private static readonly Dictionary<int, Bitmap?> Bitmaps = [];

    private static readonly Lock Gate = new();

    static TypeIcon()
    {
        TypeIdProperty.Changed.AddClassHandler<TypeIcon>((control, _) => control.OnTypeIdChanged());
        KindProperty.Changed.AddClassHandler<TypeIcon>((control, _) => control.OnTypeIdChanged());
    }

    /// <summary>EVE type id whose icon to show.</summary>
    public int TypeId
    {
        get => GetValue(TypeIdProperty);
        set => SetValue(TypeIdProperty, value);
    }

    /// <summary>Which image variant to request.</summary>
    public IconKind Kind
    {
        get => GetValue(KindProperty);
        set => SetValue(KindProperty, value);
    }

    private void OnTypeIdChanged()
    {
        var typeId = TypeId;
        if (typeId <= 0 || Cache is null)
        {
            Content = null;
            return;
        }

        lock (Gate)
        {
            if (Bitmaps.TryGetValue(typeId, out var cached))
            {
                Show(cached);
                return;
            }
        }

        // Clear first: the grid recycles this control, so the previous row's icon would
        // otherwise stay visible under the new row.
        Content = null;
        _ = LoadAsync(typeId);
    }

    private async Task LoadAsync(int typeId)
    {
        string? path;
        try
        {
            path = await Cache!.GetIconPathAsync(typeId, Kind).ConfigureAwait(false);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            return;
        }

        Bitmap? bitmap = null;
        if (path is not null)
        {
            try
            {
                bitmap = new Bitmap(path);
            }
            catch (Exception ex) when (ex is IOException or ArgumentException or NotSupportedException)
            {
                bitmap = null;
            }
        }

        lock (Gate)
        {
            Bitmaps[typeId] = bitmap;
        }

        // Back to the UI thread to touch the control, and only if this control still shows
        // the same type -- the row may have been recycled while the download ran.
        await Dispatcher.UIThread.InvokeAsync(() =>
        {
            if (TypeId == typeId)
            {
                Show(bitmap);
            }
        });
    }

    private void Show(Bitmap? bitmap)
    {
        Content = bitmap is null
            ? null
            : new Image { Source = bitmap, Width = 30, Height = 30, Stretch = Stretch.Uniform };
    }
}
