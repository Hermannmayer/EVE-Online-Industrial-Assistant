using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;

namespace Eve.Presentation.Plans;

/// <summary>Decryptor choice for T2 invention plans.</summary>
public sealed record DecryptorOption(string Name, double ProbabilityMultiplier, int RunModifier, int MeModifier, int TeModifier)
{
    public override string ToString()
        => RunModifier == 0 && MeModifier == 0 && TeModifier == 0
            ? Name
            : $"{Name} (成功率×{ProbabilityMultiplier:0.##}, 流程{RunModifier:+#;-#;0}, ME{MeModifier:+#;-#;0}, TE{TeModifier:+#;-#;0})";
}

/// <summary>Edit dialog for one production plan (Manufacturing / Invention / Copying).</summary>
public sealed partial class PlanEditViewModel : ViewModelBase
{
    /// <summary>ME upper bound.</summary>
    public const int MaxMe = 10;

    /// <summary>TE upper bound.</summary>
    public const int MaxTe = 20;

    private readonly IPlanEditCommand? _command;
    private readonly Action? _onSaved;
    private readonly long _planId;

    /// <summary>Create the dialog.</summary>
    public PlanEditViewModel(
        long planId,
        int runs,
        int parallels,
        int meLevel,
        int teLevel,
        string? notes,
        string? characterName,
        IPlanEditCommand? command = null,
        Action? onSaved = null,
        string activityType = "manufacturing",
        IReadOnlyList<string>? hangars = null,
        string? materialHangar = null,
        string? outputHangar = null)
    {
        _planId = planId;
        _command = command;
        _onSaved = onSaved;

        ActivityType = string.IsNullOrWhiteSpace(activityType) ? "manufacturing" : activityType;
        Runs = runs.ToString(CultureInfo.InvariantCulture);
        Parallels = parallels.ToString(CultureInfo.InvariantCulture);
        MeLevel = meLevel.ToString(CultureInfo.InvariantCulture);
        TeLevel = teLevel.ToString(CultureInfo.InvariantCulture);
        Notes = notes ?? string.Empty;
        CharacterName = characterName ?? string.Empty;

        Hangars = hangars is { Count: > 0 } ? hangars : ["主材料机库", "成品机库"];
        SelectedMaterialHangar = materialHangar ?? Hangars[0];
        SelectedOutputHangar = outputHangar ?? Hangars[^1];
        SelectedDecryptor = Decryptors[0];
    }

    public string ActivityType { get; }
    public bool IsInvention => string.Equals(ActivityType, "invention", StringComparison.OrdinalIgnoreCase);
    public bool IsCopying => string.Equals(ActivityType, "copying", StringComparison.OrdinalIgnoreCase);
    public bool IsManufacturing => !IsInvention && !IsCopying;

    public string RunsLabel => IsCopying ? "每份流程" : IsInvention ? "每线尝试次数" : "轮数";
    public string ParallelsLabel => IsCopying ? "产出份数" : "并行数";

    public string TotalAttemptsText
    {
        get
        {
            var r = TryPositive(Runs, out var rv) ? rv : 0;
            var p = TryPositive(Parallels, out var pv) ? pv : 0;
            return $"总尝试次数：{r * p} 次（{r} × {p}）";
        }
    }

    public IReadOnlyList<DecryptorOption> Decryptors { get; } =
    [
        new("不使用解密器", 1.0, 0, 0, 0),
        new("加速解密器 (Accelerant)", 1.2, 1, 2, 10),
        new("成就解密器 (Attainment)", 1.8, 4, -1, 4),
        new("增强解密器 (Augmentation)", 0.6, 9, -2, 2),
        new("优化解密器 (Optimized Attainment)", 1.9, 2, 1, -2),
        new("最优增强解密器 (Optimized Augmentation)", 0.9, 7, 2, 0),
        new("宇航解密器 (Parity)", 1.5, 3, 1, -2),
        new("精密解密器 (Process)", 1.1, 0, 3, 6),
        new("对称解密器 (Symmetry)", 1.0, 2, 1, 8),
    ];

    [ObservableProperty]
    public partial DecryptorOption? SelectedDecryptor { get; set; }

    public IReadOnlyList<string> Hangars { get; }

    [ObservableProperty]
    public partial string SelectedMaterialHangar { get; set; } = string.Empty;

    [ObservableProperty]
    public partial string SelectedOutputHangar { get; set; } = string.Empty;

    /// <summary>Runs.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TotalAttemptsText))]
    public partial string Runs { get; set; } = "1";

    /// <summary>Parallel lines.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(TotalAttemptsText))]
    public partial string Parallels { get; set; } = "1";

    /// <summary>Material efficiency.</summary>
    [ObservableProperty]
    public partial string MeLevel { get; set; } = "0";

    /// <summary>Time efficiency.</summary>
    [ObservableProperty]
    public partial string TeLevel { get; set; } = "0";

    /// <summary>Note.</summary>
    [ObservableProperty]
    public partial string Notes { get; set; } = string.Empty;

    /// <summary>Owning character.</summary>
    [ObservableProperty]
    public partial string CharacterName { get; set; } = string.Empty;

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Raised after a successful save so the host can close the dialog.</summary>
    public event EventHandler? Saved;

    /// <summary>Save the changes and recalculate.</summary>
    [RelayCommand]
    public void Save()
    {
        if (_command is null)
        {
            StatusText = "只读模式：无法保存。";
            return;
        }

        if (!TryPositive(Runs, out var runs))
        {
            StatusText = $"{RunsLabel}必须是正整数。";
            return;
        }

        if (!TryPositive(Parallels, out var parallels))
        {
            StatusText = $"{ParallelsLabel}必须是正整数。";
            return;
        }

        try
        {
            var result = _command.Apply(new EditPlanCommand(
                _planId,
                Runs: runs,
                Parallels: parallels,
                MeLevel: Clamp(MeLevel, MaxMe),
                TeLevel: Clamp(TeLevel, MaxTe),
                Notes: Notes,
                CharacterName: CharacterName));

            StatusText = result.Message;
            if (result.Ok)
            {
                _onSaved?.Invoke();
                Saved?.Invoke(this, EventArgs.Empty);
            }
        }
        catch (Exception ex) when (IsDatabaseFailure(ex))
        {
            StatusText = "保存失败：" + ex.Message;
        }
    }

    private static bool TryPositive(string text, out int value)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out value) && value > 0;

    private static int Clamp(string text, int max)
        => int.TryParse(text.Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var value)
            ? Math.Clamp(value, 0, max)
            : 0;

    private static bool IsDatabaseFailure(Exception exception)
        => exception.GetType().Namespace?.StartsWith("Microsoft.Data.Sqlite", StringComparison.Ordinal) == true;
}
