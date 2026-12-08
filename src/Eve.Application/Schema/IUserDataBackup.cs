namespace Eve.Application.Schema;

/// <summary>一次备份的结果。</summary>
/// <param name="Path">备份文件路径；失败时为 null。</param>
/// <param name="Bytes">备份大小。</param>
/// <param name="CleanedUp">清理掉的旧备份数。</param>
/// <param name="Error">失败原因；成功时为 null。</param>
public sealed record BackupResult(string? Path, long Bytes, int CleanedUp, string? Error);

/// <summary>用户数据备份。</summary>
/// <remarks>
/// <para>
/// **user.db 是唯一存着用户不可再生成的数据的库**（库存、计划、授权令牌）。
/// 其余三个库都能从 SDE / ESI 重新生成，只有它丢了就没了。
/// </para>
/// <para>
/// 用 `VACUUM INTO` 而不是复制文件：WAL 模式下直接拷可能拿到一个缺少
/// 未 checkpoint 事务的库，看起来正常但数据是旧的。VACUUM INTO 生成的是一致快照。
/// </para>
/// <para>
/// **备份失败不抛异常**：磁盘满、文件被占用都可能发生，
/// 而备份失败不该导致程序打不开 —— 但必须在返回值里写清原因。
/// </para>
/// </remarks>
public interface IUserDataBackup
{
    /// <summary>立即备份 user.db。</summary>
    /// <param name="keep">保留几份（超出部分按时间删最旧）。</param>
    /// <returns>备份结果。</returns>
    /// <remarks>副作用：在 backups/user/ 下写文件。</remarks>
    BackupResult Backup(int keep = 5);

    /// <summary>「每天最多一次」的自动备份。</summary>
    /// <returns>今天已备过时返回 null。</returns>
    /// <remarks>副作用：可能写备份文件。</remarks>
    BackupResult? BackupIfNeededToday(int keep = 5);

    /// <summary>列出已有备份（按时间新到旧）。</summary>
    /// <returns>备份文件路径。</returns>
    /// <remarks>纯读取，无副作用。</remarks>
    IReadOnlyList<string> ListBackups();
}
