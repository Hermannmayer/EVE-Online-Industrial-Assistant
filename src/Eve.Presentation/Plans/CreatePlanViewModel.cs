using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Application.Queries;

namespace Eve.Presentation.Plans;

/// <summary>New-plan dialog view model (v1 AddPlanDialog).</summary>
/// <remarks>
/// <para>
/// v1 collects six inputs: item, runs, parallels, ME, TE, score. Everything else
/// (hubs, facility, character, status) comes from defaults or the plan's own
/// recalculation, which is why this dialog stays small.
/// </para>
/// <para>
/// **Only <c>runs</c> and <c>parallels</c> are validated here.** ME/TE are clamped to
/// their legal ranges rather than rejected: v1 lets the spin box bottom out at 0 and
/// a typed 15 for ME silently becomes 10, which is what users already expect.
/// </para>
/// </remarks>
public sealed partial class CreatePlanViewModel : ViewModelBase
{
    /// <summary>ME upper bound (v1's ME 0-10).</summary>
    public const int MaxMe = 10;

    /// <summary>TE upper bound (v1's TE 0-20).</summary>
    public const int MaxTe = 20;

    private readonly IPlanRepository? _repository;
    private readonly IItemQuery? _items;
    private readonly Action? _onCreated;

    /// <summary>Create the dialog.</summary>
    /// <param name="repository">Plan writer; null means read-only mode.</param>
    /// <param name="items">Item lookup for resolving the product name.</param>
    /// <param name="onCreated">Called after a successful insert so the list can refresh.</param>
    public CreatePlanViewModel(IPlanRepository? repository, IItemQuery? items = null, Action? onCreated = null)
    {
        _repository = repository;
        _items = items;
        _onCreated = onCreated;
    }

    /// <summary>Product type id.</summary>
    [ObservableProperty]
    public partial string ProductTypeId { get; set; } = string.Empty;

    /// <summary>Resolved product name (filled on input change).</summary>
    [ObservableProperty]
    public partial string ProductName { get; set; } = string.Empty;

    /// <summary>Runs.</summary>
    [ObservableProperty]
    public partial string Runs { get; set; } = "1";

    /// <summary>Parallel lines.</summary>
    [ObservableProperty]
    public partial string Parallels { get; set; } = "1";

    /// <summary>Material efficiency.</summary>
    [ObservableProperty]
    public partial string MeLevel { get; set; } = "10";

    /// <summary>Time efficiency.</summary>
    [ObservableProperty]
    public partial string TeLevel { get; set; } = "20";

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Raised after a successful insert so the host can close the dialog.</summary>
    public event EventHandler? Created;

    /// <summary>Resolve the product name whenever the type id changes.</summary>
    /// <param name="value">New text.</param>
    /// <remarks>Pure lookup, no side effects.</remarks>
    partial void OnProductTypeIdChanged(string value)
    {
        if (!int.TryParse(value.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
            || typeId <= 0)
        {
            ProductName = string.Empty;
            return;
        }

        ProductName = _items?.Find(typeId)?.ZhName is { Length: > 0 } name
            ? name
            : string.Empty;
    }

    /// <summary>Create the plan.</summary>
    /// <remarks>
    /// Side effect: inserts one row into user.production_plans.
    /// Rejects rather than clamps runs/parallels: a plan worth zero runs would sit in
    /// the list contributing nothing, and the user would not know why.
    /// </remarks>
    [RelayCommand]
    public void Create()
    {
        if (_repository is null)
        {
            StatusText = "只读模式：无法新建计划。";
            return;
        }

        if (!int.TryParse(ProductTypeId.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var typeId)
            || typeId <= 0)
        {
            StatusText = "请填写有效的物品类型 ID。";
            return;
        }

        if (!TryPositive(Runs, out var runs))
        {
            StatusText = "流程数必须是正整数。";
            return;
        }

        if (!TryPositive(Parallels, out var parallels))
        {
            StatusText = "并行数必须是正整数。";
            return;
        }

        var me = ClampLevel(MeLevel, MaxMe);
        var te = ClampLevel(TeLevel, MaxTe);

        var name = string.IsNullOrWhiteSpace(ProductName)
            ? typeId.ToString(CultureInfo.InvariantCulture)
            : ProductName;

        try
        {
            var id = _repository.Create(new CreatePlanCommand(
                ProductTypeId: typeId,
                ProductName: name,
                BlueprintTypeId: null,
                Runs: runs,
                Parallels: parallels,
                MeLevel: me,
                TeLevel: te,
                MaterialHub: "Jita",
                SellHub: "Jita",
                Facility: string.Empty,
                CharacterName: string.Empty,
                Status: "pending",
                Profit: 0,
                Margin: 0,
                Score: 0,
                MaterialCost: 0));

            StatusText = $"已新建计划 {id}：{name}";
            _onCreated?.Invoke();
            Created?.Invoke(this, EventArgs.Empty);
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "写入失败：" + ex.Message;
        }
    }

    private static bool TryPositive(string text, out int value)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value) && value > 0;

    /// <summary>Clamp a level into [0, max], treating junk as 0.</summary>
    /// <param name="text">Raw text.</param>
    /// <param name="max">Upper bound.</param>
    /// <returns>Clamped level.</returns>
    /// <remarks>
    /// Clamped rather than rejected: v1's spin boxes bottom out at 0 and cap at the max,
    /// so a typed 15 for ME becoming 10 matches what users already saw.
    /// </remarks>
    private static int ClampLevel(string text, int max)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? Math.Clamp(value, 0, max)
            : 0;

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}