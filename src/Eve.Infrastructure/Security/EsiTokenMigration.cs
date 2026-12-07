using Eve.Application.Security;
using Eve.Domain.Security;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Security;

/// <summary>
/// 把 <c>user.esi_tokens</c> 里的**明文/降级 base64** 凭据加密后写回。
/// </summary>
/// <remarks>
/// <para>
/// v1 只对 AI Key 用了 DPAPI，ESI 的 <c>refresh_token</c> / <c>access_token</c> 一直是明文 TEXT。
/// 这不是「以后注意」的问题：库一旦被复制（备份、同步盘、发给别人 debug），
/// 里面的 refresh token 就是可直接使用的长期凭据。
/// </para>
/// <para>
/// 迁移是**幂等**的：已带已知前缀的行原样跳过，可以反复运行。
/// 解不开的旧数据（换机器导致的 DPAPI 失配）不删除、不覆盖，只计数上报，
/// 由用户在 UI 里重新授权 —— 静默丢 token 比留个解不开的密文更糟。
/// </para>
/// </remarks>
public sealed class EsiTokenMigration
{
    private const string SelectSql =
        "SELECT character_id, refresh_token, access_token FROM user.esi_tokens ORDER BY character_id";

    private const string UpdateSql =
        "UPDATE user.esi_tokens SET refresh_token = $refresh, access_token = $access WHERE character_id = $id";

    private readonly ISecretProtector _protector;

    /// <summary>创建迁移器。</summary>
    /// <param name="protector">凭据保护实现；必须真的能加密。</param>
    public EsiTokenMigration(ISecretProtector protector)
    {
        ArgumentNullException.ThrowIfNull(protector);
        _protector = protector;
    }

    /// <summary>扫描并加密所有未受保护的凭据。</summary>
    /// <param name="connection">已挂载 user 库、且**可写**的连接。</param>
    /// <returns>迁移结果统计。</returns>
    /// <remarks>副作用：更新 esi_tokens 中未受保护的行。可重复调用。</remarks>
    public EsiTokenMigrationResult Migrate(SqliteConnection connection)
    {
        ArgumentNullException.ThrowIfNull(connection);

        if (!_protector.IsAvailable)
        {
            throw new PlatformNotSupportedException(
                "没有可用的加密后端，拒绝在磁盘上留下明文 token。");
        }

        var pending = new List<(long CharacterId, string Refresh, string? Access)>();
        var seen = 0;
        var alreadyProtected = 0;
        var undecryptable = 0;

        using (var select = connection.CreateCommand())
        {
            select.CommandText = SelectSql;
            using var reader = select.ExecuteReader();
            while (reader.Read())
            {
                seen++;
                var characterId = reader.GetInt64(0);
                var refresh = reader.IsDBNull(1) ? string.Empty : reader.GetString(1);
                var access = reader.IsDBNull(2) ? null : reader.GetString(2);

                if (SecretEnvelope.IsProtected(refresh) && (access is null || SecretEnvelope.IsProtected(access)))
                {
                    // 已经是密文（或本来就是 b64 降级，下面单独处理）。
                    if (!SecretEnvelope.IsUnencryptedFallback(refresh))
                    {
                        alreadyProtected++;
                        continue;
                    }
                }

                // 解不开的旧密文（换机器）：不覆盖，只计数。
                if (SecretEnvelope.IsProtected(refresh) && _protector.TryUnprotect(refresh) is null)
                {
                    undecryptable++;
                    continue;
                }

                pending.Add((characterId, refresh, access));
            }
        }

        var migrated = 0;
        foreach (var (characterId, refresh, access) in pending)
        {
            using var update = connection.CreateCommand();
            update.CommandText = UpdateSql;
            update.Parameters.AddWithValue("$refresh", _protector.Protect(refresh));
            update.Parameters.AddWithValue("$access", access is null ? DBNull.Value : _protector.Protect(access));
            update.Parameters.AddWithValue("$id", characterId);
            update.ExecuteNonQuery();
            migrated++;
        }

        return new EsiTokenMigrationResult(seen, migrated, alreadyProtected, undecryptable);
    }
}

/// <summary>一次迁移的结果。</summary>
/// <param name="Seen">扫描到的凭据行数。</param>
/// <param name="Migrated">本次加密写回的行数。</param>
/// <param name="AlreadyProtected">已经是密文的行数（跳过）。</param>
/// <param name="Undecryptable">解不开因而未改动的行数（需要用户重新授权）。</param>
public readonly record struct EsiTokenMigrationResult(
    int Seen,
    int Migrated,
    int AlreadyProtected,
    int Undecryptable);
