using System.Collections.ObjectModel;
using System.Globalization;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Rigs;
using Eve.Application.Settings;
using Eve.Domain.Industry;

namespace Eve.Presentation.Dialogs;

/// <summary>One hangar's industry configuration, editable.</summary>
public sealed partial class HangarEditRow : ViewModelBase
{
    /// <summary>Facility types this program understands, in menu order.</summary>
    /// <remarks>
    /// Labels are Chinese because that is what the user sees in game; the stored value stays the
    /// English key so a translation change cannot silently turn a Raitaru into an NPC station.
    /// </remarks>
    public static IReadOnlyList<string> FacilityLabels { get; } =
        ["NPC 空间站", "莱塔卢 Raitaru", "阿兹贝尔 Azbel", "索迪约 Sotiyo", "精炼 Athanor", "精炼 Tatara"];

    /// <summary>Stored values, positionally matched to <see cref="FacilityLabels"/>.</summary>
    public static IReadOnlyList<string> FacilityValues { get; } =
        ["npc", "raitaru", "azbel", "sotiyo", "athanor", "tatara"];

    private readonly IReadOnlyList<RigBonus> _rigs;

    /// <summary>Create a row from stored configuration.</summary>
    /// <param name="config">Stored configuration.</param>
    /// <param name="rigs">Rig catalogue, for the preview.</param>
    public HangarEditRow(HangarIndustryConfig config, IReadOnlyList<RigBonus> rigs)
    {
        ArgumentNullException.ThrowIfNull(config);
        _rigs = rigs ?? [];
        HangarId = config.HangarId;
        Name = config.Name;
        SolarSystemId = config.SolarSystemId;

        var stored = (config.FacilityType ?? "npc").Trim().ToLowerInvariant();
        var index = FacilityValues.ToList().IndexOf(stored);
        FacilityIndex = index < 0 ? 0 : index;
        TaxPercent = config.FacilityTaxPercent;
        RigIdsText = string.Join(", ", config.RigTypeIds);

        RefreshPreview();
    }

    /// <summary>Hangar id; not editable.</summary>
    public long HangarId { get; }

    /// <summary>Hangar name; owned by the inventory side, shown read-only.</summary>
    public string Name { get; }

    /// <summary>Solar system; shown read-only.</summary>
    public int? SolarSystemId { get; }

    /// <summary>Selected facility type index.</summary>
    [ObservableProperty]
    public partial int FacilityIndex { get; set; }

    /// <summary>Facility tax in percent; null for NPC stations.</summary>
    [ObservableProperty]
    public partial double? TaxPercent { get; set; }

    /// <summary>Rig type ids, comma separated.</summary>
    [ObservableProperty]
    public partial string RigIdsText { get; set; } = string.Empty;

    /// <summary>Human-readable result of the current settings.</summary>
    [ObservableProperty]
    public partial string PreviewText { get; set; } = string.Empty;

    /// <summary>The stored facility value for the current selection.</summary>
    public string FacilityType => FacilityValues[Math.Clamp(FacilityIndex, 0, FacilityValues.Count - 1)];

    /// <summary>Parse <see cref="RigIdsText"/> into rig ids, ignoring junk.</summary>
    /// <returns>Distinct ids in typed order.</returns>
    /// <remarks>
    /// Junk is ignored rather than rejected: the box is typed by hand, and refusing to save over
    /// a stray comma would make the page feel hostile.
    /// </remarks>
    public IReadOnlyList<int> RigIds()
    {
        var ids = new List<int>();
        foreach (var part in (RigIdsText ?? string.Empty).Split(',', StringSplitOptions.RemoveEmptyEntries))
        {
            if (int.TryParse(part.Trim(), CultureInfo.InvariantCulture, out var id) && !ids.Contains(id))
            {
                ids.Add(id);
            }
        }

        return ids;
    }

    /// <summary>Recompute <see cref="PreviewText"/> from the current settings.</summary>
    /// <remarks>
    /// Shows what the structure gives, and says so plainly when it gives nothing: the point of
    /// this dialog is that a job run in the wrong hangar costs up to 30% more, and a flat
    /// 1.0000 is the number that tells the user that.
    /// </remarks>
    public void RefreshPreview()
    {
        var facility = FacilityBonuses.For(FacilityType);

        // NPC 空间站没有改装件槽。仍然把配置里的 id 算进产率，会给出一个用户在那个
        // 空间站根本拿不到的加成 —— 而预览的全部价值就是「这里到底能拿到多少」。
        var isStructure = !string.Equals(FacilityType, "npc", StringComparison.OrdinalIgnoreCase);
        var configured = RigIds();
        var ids = isStructure ? configured : Array.Empty<int>();
        var unknown = ids.Where(id => _rigs.All(rig => rig.TypeId != id)).ToList();

        var material = ids.Select(id => _rigs.FirstOrDefault(rig => rig.TypeId == id)?.MaterialBonus ?? 0);
        var time = ids.Select(id => _rigs.FirstOrDefault(rig => rig.TypeId == id)?.TimeBonus ?? 0);
        var combined = FacilityBonuses.CombineRigs(material, time);

        var text = string.Format(
            CultureInfo.CurrentCulture,
            "材料 {0:0.0000} × 时间 {1:0.0000}",
            facility.Material * combined.Material,
            facility.Time * combined.Time);

        if (TaxPercent is { } tax && tax > 0)
        {
            text += string.Format(CultureInfo.CurrentCulture, " × 税 {0:0.##}%", tax);
        }

        if (!isStructure && configured.Count > 0)
        {
            text += "（NPC 空间站没有改装件槽，配置里的改装件不生效）";
        }

        if (unknown.Count > 0)
        {
            text += "（有未识别的改装件：" + string.Join(", ", unknown) + "）";
        }

        PreviewText = text;
    }

    partial void OnFacilityIndexChanged(int value) => RefreshPreview();

    partial void OnRigIdsTextChanged(string value) => RefreshPreview();

    partial void OnTaxPercentChanged(double? value) => RefreshPreview();
}

/// <summary>Hangar facility, tax and rig configuration.</summary>
/// <remarks>
/// <para>
/// This is the face of the feature the whole cost side depends on: every material, time and fee
/// number in this program is multiplied by what is configured here, and until now there was no
/// way to configure it.
/// </para>
/// <para>
/// Only the three stored fields are editable. Creating, renaming and deleting hangars is not
/// offered because the hangar rows belong to the inventory import and the service deliberately
/// does not touch the name; offering the buttons anyway would be a lie.
/// </para>
/// </remarks>
public sealed partial class HangarSettingsViewModel : ViewModelBase
{
    private readonly IHangarConfigService? _hangars;
    private readonly IRigBonusQuery? _rigs;
    private readonly IAppSettingsStore? _settings;
    private readonly List<long> _hangarIds = [];

    /// <summary>Create the model.</summary>
    /// <param name="hangars">Hangar configuration; null shows an empty page.</param>
    /// <param name="rigs">Rig catalogue.</param>
    /// <param name="settings">Settings, for the default hangars.</param>
    public HangarSettingsViewModel(
        IHangarConfigService? hangars,
        IRigBonusQuery? rigs,
        IAppSettingsStore? settings)
    {
        _hangars = hangars;
        _rigs = rigs;
        _settings = settings;
        Reload();
    }

    /// <summary>Editable rows, one per hangar.</summary>
    public ObservableCollection<HangarEditRow> Rows { get; } = [];

    /// <summary>Hangar names for the default-material picker.</summary>
    public ObservableCollection<string> DefaultMaterialChoices { get; } = [];

    /// <summary>Hangar names for the default-output picker.</summary>
    public ObservableCollection<string> DefaultProductChoices { get; } = [];

    /// <summary>Selected default material hangar index; -1 means unset.</summary>
    [ObservableProperty]
    public partial int DefaultMaterialIndex { get; set; } = -1;

    /// <summary>Selected default output hangar index; -1 means unset.</summary>
    [ObservableProperty]
    public partial int DefaultProductIndex { get; set; } = -1;

    /// <summary>Status line.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = string.Empty;

    /// <summary>Load every hangar.</summary>
    [RelayCommand]
    public void Reload()
    {
        Rows.Clear();
        DefaultMaterialChoices.Clear();
        DefaultProductChoices.Clear();
        _hangarIds.Clear();

        if (_hangars is null)
        {
            StatusText = "机库配置不可用：数据库未就绪。";
            return;
        }

        try
        {
            var rigs = _rigs?.ListAll() ?? [];
            foreach (var config in _hangars.ListAll())
            {
                Rows.Add(new HangarEditRow(config, rigs));
                DefaultMaterialChoices.Add(config.Name);
                DefaultProductChoices.Add(config.Name);
                _hangarIds.Add(config.HangarId);
            }

            var settings = _settings?.Load();
            DefaultMaterialIndex = IndexOf(settings?.DefaultMaterialHangarId);
            DefaultProductIndex = IndexOf(settings?.DefaultProductHangarId);

            StatusText = Rows.Count == 0
                ? "还没有机库。先从库存页导入或新建机库。"
                : $"{Rows.Count} 个机库，{rigs.Count} 种改装件可选";
        }
        catch (InvalidOperationException ex)
        {
            StatusText = "读取失败：" + ex.Message;
        }
    }

    private int IndexOf(long? hangarId) => hangarId is { } id ? _hangarIds.IndexOf(id) : -1;

    /// <summary>Write every edited row back.</summary>
    /// <returns>True when all rows saved.</returns>
    /// <remarks>
    /// Not a <c>[RelayCommand]</c>: the toolkit cannot wrap a bool-returning method, and the
    /// caller needs the result to decide between closing the dialog and staying open with the
    /// error visible.
    /// </remarks>
    public bool Save()
    {
        if (_hangars is null)
        {
            StatusText = "机库配置不可用：数据库未就绪。";
            return false;
        }

        var saved = 0;
        try
        {
            foreach (var row in Rows)
            {
                _hangars.Save(new HangarIndustryConfig(
                    row.HangarId,
                    row.Name,
                    row.SolarSystemId,
                    row.FacilityType,
                    row.TaxPercent,
                    row.RigIds()));
                saved++;
            }
        }
        catch (InvalidOperationException ex)
        {
            StatusText = $"保存失败（已存 {saved} 个）：{ex.Message}";
            return false;
        }

        SaveDefaults();
        StatusText = $"已保存 {saved} 个机库的配置。";
        return true;
    }

    private void SaveDefaults()
    {
        if (_settings is null)
        {
            return;
        }

        var current = _settings.Load();
        var material = DefaultMaterialIndex >= 0 && DefaultMaterialIndex < _hangarIds.Count
            ? _hangarIds[DefaultMaterialIndex]
            : (long?)null;
        var product = DefaultProductIndex >= 0 && DefaultProductIndex < _hangarIds.Count
            ? _hangarIds[DefaultProductIndex]
            : (long?)null;

        _settings.Save(current with
        {
            DefaultMaterialHangarId = material,
            DefaultProductHangarId = product,
        });
    }
}
