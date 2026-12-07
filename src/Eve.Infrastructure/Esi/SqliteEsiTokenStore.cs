using Eve.Application.Esi;
using Eve.Application.Security;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Esi;

/// <summary>ESI 令牌仓储的 SQLite 实现。**读写 user 库**，令牌列经 <see cref="ISecretProtector"/> 加密。</summary>
/// <remarks>
/// <para>
/// 表中的 <c>refresh_token</c> / <c>access_token</c> 两列落盘时是 <c>dpapi:</c> 密文。
/// 表结构本身不用改 —— v1 那两列就是 TEXT，密文照样能塞进去，
/// 旧库里的明文行会被 <c>EsiTokenMigration</c> 就地迁移。
/// </para>
/// </remarks>
public sealed class SqliteEsiTokenStore : IEsiTokenStore
{
    private const string SelectSql =
        "SELECT character_id, character_name, refresh_token, access_token, access_expires_at " +
        "FROM user.esi_tokens ORDER BY character_name";

    private readonly EveDatabase _database;
    private readonly ISecretProtector _protector;
    private int _unreadable;

    /// <summary>创建仓储。</summary>
    /// <param name="database">连接工厂。</param>
    /// <param name="protector">凭据保护实现。</param>
    public SqliteEsiTokenStore(EveDatabase database, ISecretProtector protector)
    {
        ArgumentNullException.ThrowIfNull(database);
        ArgumentNullException.ThrowIfNull(protector);
        _database = database;
        _protector = protector;
    }

    /// <inheritdoc />
    public int GetUnreadableCount() => _unreadable;

    /// <inheritdoc />
    public Task<IReadOnlyList<EsiToken>> ListAsync(CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();

        var tokens = new List<EsiToken>();
        var unreadable = 0;

        using (var scope = _database.AcquireReadOnly(DatabaseAlias.User))
        using (var command = scope.CreateCommand(SelectSql))
        using (var reader = command.ExecuteReader())
        {
            while (reader.Read())
            {
                var characterId = reader.GetInt32(0);
                var characterName = reader.IsDBNull(1) ? string.Empty : reader.GetString(1);

                // 解不开（密钥换了、数据坏了、旧版明文格式不认识）→ 跳过该条并计数，
                // 不抛异常：一行坏数据不该让整个角色列表打不开。
                var refresh = _protector.TryUnprotect(reader.IsDBNull(2) ? null : reader.GetString(2));
                if (string.IsNullOrWhiteSpace(refresh))
                {
                    unreadable++;
                    continue;
                }

                var access = _protector.TryUnprotect(reader.IsDBNull(3) ? null : reader.GetString(3));
                DateTimeOffset? expiresAt = null;
                if (!reader.IsDBNull(4)
                    && DateTimeOffset.TryParse(
                        reader.GetString(4),
                        System.Globalization.CultureInfo.InvariantCulture,
                        System.Globalization.DateTimeStyles.AssumeUniversal,
                        out var parsed))
                {
                    expiresAt = parsed;
                }

                tokens.Add(new EsiToken(characterId, characterName, refresh, access, expiresAt));
            }
        }

        _unreadable = unreadable;
        return Task.FromResult<IReadOnlyList<EsiToken>>(tokens);
    }

    /// <inheritdoc />
    public Task SaveAsync(EsiToken token, CancellationToken cancellationToken = default)
    {
        ArgumentNullException.ThrowIfNull(token);
        cancellationToken.ThrowIfCancellationRequested();

        // 加密不可用时这里会抛 PlatformNotSupportedException ——
        // 契约要求「做不到加密就抛」，绝不降级成明文（v1 的老毛病）。
        var refreshCipher = _protector.Protect(token.RefreshToken);
        var accessCipher = token.AccessToken is null ? null : _protector.Protect(token.AccessToken);

        using (var scope = _database.Acquire(DatabaseAlias.User))
        using (var transaction = scope.Connection.BeginTransaction())
        {
            using var command = scope.CreateCommand(
                "INSERT INTO user.esi_tokens" +
                " (character_id, character_name, refresh_token, access_token, access_expires_at, updated_at)" +
                " VALUES ($id, $name, $refresh, $access, $expires, datetime('now','localtime'))" +
                " ON CONFLICT(character_id) DO UPDATE SET" +
                "   character_name = excluded.character_name," +
                "   refresh_token = excluded.refresh_token," +
                "   access_token = excluded.access_token," +
                "   access_expires_at = excluded.access_expires_at," +
                "   updated_at = excluded.updated_at");

            command.Transaction = transaction;
            command.Parameters.AddWithValue("$id", token.CharacterId);
            command.Parameters.AddWithValue("$name", token.CharacterName);
            command.Parameters.AddWithValue("$refresh", refreshCipher);
            command.Parameters.AddWithValue("$access", (object?)accessCipher ?? DBNull.Value);
            command.Parameters.AddWithValue(
                "$expires",
                token.AccessExpiresAt?.ToString("yyyy-MM-ddTHH:mm:ssZ", System.Globalization.CultureInfo.InvariantCulture)
                    ?? (object)DBNull.Value);

            command.ExecuteNonQuery();
            transaction.Commit();
        }

        return Task.CompletedTask;
    }

    /// <inheritdoc />
    public Task<bool> DeleteAsync(int characterId, CancellationToken cancellationToken = default)
    {
        cancellationToken.ThrowIfCancellationRequested();

        using var scope = _database.Acquire(DatabaseAlias.User);
        using var command = scope.CreateCommand("DELETE FROM user.esi_tokens WHERE character_id = $id");
        command.Parameters.AddWithValue("$id", characterId);

        return Task.FromResult(command.ExecuteNonQuery() > 0);
    }
}
