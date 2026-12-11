using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Eve.Application.Esi;
using Eve.Application.Queries;

namespace Eve.Presentation.Dialogs;

/// <summary>ViewModel for <c>CharacterManagerWindow</c> (人物与 ESI 授权管理).</summary>
public sealed partial class CharacterManagerViewModel : ViewModelBase
{
    private readonly IEsiTokenStore? _tokens;
    private readonly ICharacterSkillSyncService? _skillSync;
    private readonly IEsiLoginFlow? _loginFlow;
    private readonly IEsiLoginOptionsFactory? _optionsFactory;
    private readonly ILineCapacityQuery? _capacityQuery;

    /// <summary>Optional close callback invoked by the host window.</summary>
    public Action<bool?>? RequestClose { get; set; }

    /// <summary>Creates the character manager ViewModel.</summary>
    public CharacterManagerViewModel(
        IEsiTokenStore? tokens = null,
        ICharacterSkillSyncService? skillSync = null,
        IEsiLoginFlow? loginFlow = null,
        IEsiLoginOptionsFactory? optionsFactory = null,
        ILineCapacityQuery? capacityQuery = null)
    {
        _tokens = tokens;
        _skillSync = skillSync;
        _loginFlow = loginFlow;
        _optionsFactory = optionsFactory;
        _capacityQuery = capacityQuery;
    }

    /// <summary>Authorized ESI characters.</summary>
    public ObservableCollection<EsiToken> Characters { get; } = [];

    /// <summary>Selected character token.</summary>
    [ObservableProperty]
    public partial EsiToken? SelectedCharacter { get; set; }

    /// <summary>Status message.</summary>
    [ObservableProperty]
    public partial string StatusText { get; set; } = "就绪";

    /// <summary>Capacity summary preview for the selected character.</summary>
    [ObservableProperty]
    public partial string CapacityPreviewText { get; set; } = "制造槽位：— | 科研槽位：— | 反应槽位：—";

    /// <summary>Whether a network operation is in progress.</summary>
    [ObservableProperty]
    public partial bool IsBusy { get; set; }

    partial void OnSelectedCharacterChanged(EsiToken? value)
    {
        if (value is null || _capacityQuery is null)
        {
            CapacityPreviewText = "制造槽位：— | 科研槽位：— | 反应槽位：—";
            return;
        }

        _ = LoadCapacityPreviewAsync(value.CharacterName);
    }

    /// <summary>Loads authorized characters from token store.</summary>
    [RelayCommand]
    public async Task LoadAsync()
    {
        if (_tokens is null)
        {
            StatusText = "ESI 令牌仓储不可用。";
            return;
        }

        var list = await _tokens.ListAsync().ConfigureAwait(true);
        Characters.Clear();
        foreach (var token in list)
        {
            Characters.Add(token);
        }

        if (Characters.Count > 0 && SelectedCharacter is null)
        {
            SelectedCharacter = Characters[0];
        }

        StatusText = $"已授权 {Characters.Count} 个角色";
    }

    /// <summary>Synchronizes ESI skills for the selected character.</summary>
    [RelayCommand]
    private async Task SyncSkillsAsync()
    {
        if (_skillSync is null || SelectedCharacter is null || IsBusy)
        {
            return;
        }

        IsBusy = true;
        try
        {
            var result = await _skillSync.SyncCharacterSkillsAsync((int)SelectedCharacter.CharacterId).ConfigureAwait(true);
            StatusText = $"已同步 {SelectedCharacter.CharacterName}：{result.SkillCount} 项技能，{result.TotalSp:N0} SP";
            await LoadCapacityPreviewAsync(SelectedCharacter.CharacterName).ConfigureAwait(true);
        }
        finally
        {
            IsBusy = false;
        }
    }

    /// <summary>Starts a new ESI OAuth login flow.</summary>
    [RelayCommand]
    private async Task AuthorizeNewAsync()
    {
        if (_loginFlow is null || _optionsFactory is null || IsBusy)
        {
            StatusText = "请先在系统设置中配置 ESI Client ID。";
            return;
        }

        IsBusy = true;
        try
        {
            var options = _optionsFactory.Create();
            if (options is null)
            {
                StatusText = "请先在系统设置中配置有效的 ESI Client ID。";
                return;
            }

            var pending = await _loginFlow.BeginAsync().ConfigureAwait(true);
            StatusText = $"请在浏览器中完成授权：{pending.AuthorizeUrl}";
            _ = await _loginFlow.WaitForCallbackAsync(pending).ConfigureAwait(true);
            await LoadAsync().ConfigureAwait(true);
        }
        finally
        {
            IsBusy = false;
        }
    }

    /// <summary>Removes the selected character token.</summary>
    [RelayCommand]
    private async Task UnlinkAsync()
    {
        if (_tokens is null || SelectedCharacter is null)
        {
            return;
        }

        var name = SelectedCharacter.CharacterName;
        await _tokens.DeleteAsync((int)SelectedCharacter.CharacterId).ConfigureAwait(true);
        SelectedCharacter = null;
        await LoadAsync().ConfigureAwait(true);
        StatusText = $"已解绑角色「{name}」";
    }

    /// <summary>Closes the dialog.</summary>
    [RelayCommand]
    private void Close() => RequestClose?.Invoke(true);

    private async Task LoadCapacityPreviewAsync(string characterName)
    {
        if (_capacityQuery is null)
        {
            return;
        }

        var lines = await _capacityQuery.GetAllAsync().ConfigureAwait(true);
        var match = lines.FirstOrDefault(l => string.Equals(l.CharacterName, characterName, StringComparison.OrdinalIgnoreCase));
        if (match is null)
        {
            CapacityPreviewText = "暂无该角色的产线容量记录";
            return;
        }

        CapacityPreviewText = $"制造 {match.ManufacturingUsed}/{match.ManufacturingMax} | 科研 {match.ScienceUsed}/{match.ScienceMax} | 反应 {match.ReactionUsed}/{match.ReactionMax}";
    }
}
