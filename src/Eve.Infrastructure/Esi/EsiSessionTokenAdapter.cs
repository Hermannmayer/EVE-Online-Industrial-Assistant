using Eve.Application.Esi;

namespace Eve.Infrastructure.Esi;

/// <summary>把 <see cref="IEsiTokenStore"/> 适配成 <see cref="IEsiSessionDependencies"/>。</summary>
/// <remarks>
/// 两个接口看着重复，但职责不同：store 是「仓储」（列表/保存/删除），
/// 会话需要的只是「按角色取一个 + 存回去 + 删掉」。
/// 适配层把按 id 查找这件事收在这里，避免会话层去拉全表。
/// </remarks>
public sealed class EsiSessionTokenAdapter : IEsiSessionDependencies
{
    private readonly IEsiTokenStore _store;

    /// <summary>创建适配器。</summary>
    /// <param name="store">令牌仓储。</param>
    public EsiSessionTokenAdapter(IEsiTokenStore store)
    {
        ArgumentNullException.ThrowIfNull(store);
        _store = store;
    }

    /// <inheritdoc />
    public async Task<EsiToken?> FindAsync(int characterId, CancellationToken cancellationToken = default)
    {
        var all = await _store.ListAsync(cancellationToken).ConfigureAwait(false);
        return all.FirstOrDefault(t => t.CharacterId == characterId);
    }

    /// <inheritdoc />
    public Task SaveAsync(EsiToken token, CancellationToken cancellationToken = default)
        => _store.SaveAsync(token, cancellationToken);

    /// <inheritdoc />
    public Task DeleteAsync(int characterId, CancellationToken cancellationToken = default)
        => _store.DeleteAsync(characterId, cancellationToken);
}
