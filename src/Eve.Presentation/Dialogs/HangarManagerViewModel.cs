using System.Collections.ObjectModel;
using System.Globalization;
using System.Text.Json;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Commands;
using Eve.Domain.Industry;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>HangarManagerWindow</c> (机库与设施配置).</summary>
public sealed partial class HangarManagerViewModel : ViewModelBase
{
    private readonly IHangarConfigRepository? _repository;

    /// <summary>Optional close callback invoked by the host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the hangar manager ViewModel.</summary>
    /// <param name="repository">Optional hangar configuration repository.</param>
    public HangarManagerViewModel(IHangarConfigRepository? repository = null)
    {
        _repository = repository;
    }

    /// <summary>Configured hangars.</summary>
    public ObservableCollection<HangarFacilityConfig> Hangars { get; } = [];

    /// <summary>Supported facility types.</summary>
    public IReadOnlyList<string> FacilityTypes { get; } =
        ["NPC Station", "Raitaru", "Azbel", "Sotiyo", "Athanor", "Tatara"];

    /// <summary>Currently selected hangar.</summary>
    [ObservableProperty]
    public partial HangarFacilityConfig? SelectedHangar { get; set; }

    /// <summary>Editable name.</summary>
    [ObservableProperty]
    public partial string Name { get; set; } = string.Empty;

    /// <summary>Editable notes.</summary>
    [ObservableProperty]
    public partial string Notes { get; set; } = string.Empty;

    /// <summary>Editable solar system id text.</summary>
    [ObservableProperty]
    public partial string SolarSystemIdText { get; set; } = string.Empty;

    /// <summary>Editable facility type.</summary>
    [ObservableProperty]
    public partial string FacilityType { get; set; } = "Raitaru";

    /// <summary>Editable facility tax percentage text.</summary>
    [ObservableProperty]
    public partial string FacilityTaxText { get; set; } = "1.0";

    /// <summary>Editable rigs JSON array.</summary>
    [ObservableProperty]
    public partial string RigsJson { get; set; } = "[]";

    /// <summary>Status message.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    partial void OnSelectedHangarChanged(HangarFacilityConfig? value)
    {
        if (value is null)
        {
            return;
        }

        Name = value.Name;
        Notes = value.Notes;
        SolarSystemIdText = value.SolarSystemId?.ToString(CultureInfo.InvariantCulture) ?? string.Empty;
        FacilityType = string.IsNullOrWhiteSpace(value.FacilityType) ? "Raitaru" : value.FacilityType;
        FacilityTaxText = (value.FacilityTax * 100.0).ToString("0.##", CultureInfo.InvariantCulture);
        RigsJson = JsonSerializer.Serialize(value.Rigs);
    }

    /// <summary>Loads all hangars from the repository.</summary>
    [RelayCommand]
    public async Task LoadAsync()
    {
        if (_repository is null)
        {
            StatusText = "只读模式：机库配置仓储未连接。";
            return;
        }

        var list = await _repository.ListAllAsync().ConfigureAwait(true);
        Hangars.Clear();
        foreach (var item in list)
        {
            Hangars.Add(item);
        }

        if (Hangars.Count > 0 && SelectedHangar is null)
        {
            SelectedHangar = Hangars[0];
        }

        StatusText = $"已加载 {Hangars.Count} 个机库";
    }

    /// <summary>Creates a new hangar configuration.</summary>
    [RelayCommand]
    private async Task AddAsync()
    {
        if (_repository is null)
        {
            StatusText = "仓储未连接。";
            return;
        }

        var newName = string.IsNullOrWhiteSpace(Name) ? $"新机库 {Hangars.Count + 1}" : Name.Trim();
        var rigs = ParseRigs(RigsJson);
        int? systemId = int.TryParse(SolarSystemIdText, NumberStyles.Integer, CultureInfo.InvariantCulture, out var sid) ? sid : null;
        var tax = double.TryParse(FacilityTaxText, NumberStyles.Float, CultureInfo.InvariantCulture, out var pct) ? pct / 100.0 : 0.01;

        var id = await _repository.CreateAsync(newName, Notes, systemId, FacilityType, tax, rigs).ConfigureAwait(true);
        await LoadAsync().ConfigureAwait(true);
        SelectedHangar = Hangars.FirstOrDefault(h => h.Id == id) ?? SelectedHangar;
        StatusText = $"已新建机库「{newName}」";
    }

    /// <summary>Saves edits to the selected hangar.</summary>
    [RelayCommand]
    private async Task SaveAsync()
    {
        if (_repository is null || SelectedHangar is null)
        {
            StatusText = "请先选择一个机库。";
            return;
        }

        var rigs = ParseRigs(RigsJson);
        int? systemId = int.TryParse(SolarSystemIdText, NumberStyles.Integer, CultureInfo.InvariantCulture, out var sid) ? sid : null;
        var tax = double.TryParse(FacilityTaxText, NumberStyles.Float, CultureInfo.InvariantCulture, out var pct) ? pct / 100.0 : 0.01;

        var updated = SelectedHangar with
        {
            Name = string.IsNullOrWhiteSpace(Name) ? SelectedHangar.Name : Name.Trim(),
            Notes = Notes,
            SolarSystemId = systemId,
            FacilityType = FacilityType,
            FacilityTax = tax,
            Rigs = rigs,
        };

        await _repository.UpdateAsync(updated).ConfigureAwait(true);
        await LoadAsync().ConfigureAwait(true);
        SelectedHangar = Hangars.FirstOrDefault(h => h.Id == updated.Id);
        StatusText = $"已保存「{updated.Name}」";
    }

    /// <summary>Deletes the selected hangar.</summary>
    [RelayCommand]
    private async Task DeleteAsync()
    {
        if (_repository is null || SelectedHangar is null)
        {
            return;
        }

        var id = SelectedHangar.Id;
        await _repository.DeleteAsync(id).ConfigureAwait(true);
        SelectedHangar = null;
        await LoadAsync().ConfigureAwait(true);
        StatusText = "已删除选中机库";
    }

    /// <summary>Closes the dialog with confirmation.</summary>
    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);

    private static IReadOnlyList<string> ParseRigs(string json)
    {
        if (string.IsNullOrWhiteSpace(json))
        {
            return [];
        }

        try
        {
            return JsonSerializer.Deserialize<List<string>>(json) ?? [];
        }
        catch (JsonException)
        {
            return json.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        }
    }
}
