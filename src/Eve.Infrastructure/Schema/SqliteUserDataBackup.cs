using System.Globalization;
using Eve.Application.Schema;
using Eve.Infrastructure.Data;
using Microsoft.Data.Sqlite;

namespace Eve.Infrastructure.Schema;

/// <summary>用 VACUUM INTO 备份 user.db。</summary>
/// <remarks>
/// <para>
/// 目录布局照 v1：<c>&lt;库目录&gt;/backups/user/user-&lt;ts&gt;.db</c>，
/// 与「迁移前快照」分开两层 —— 两边的保留策略各管各的，混在一起会互相删掉对方的。
/// </para>
/// <para>
/// **不用 File.Copy**：user.db 跑在 WAL 模式，直接拷 .db 可能拿不到尚未 checkpoint
/// 的事务，得到一个「看起来正常但数据是旧的」备份。VACUUM INTO 产出的是一致的快照。
/// </para>
/// </remarks>
public sealed class SqliteUserDataBackup : IUserDataBackup
{
    private readonly string _userPath;
    private readonly string _backupDirectory;

    /// <summary>创建备份器。</summary>
    /// <param name="paths">四个库的路径（只用到 User）。</param>
    public SqliteUserDataBackup(EveDatabasePaths paths)
    {
        ArgumentNullException.ThrowIfNull(paths);
        _userPath = paths.User;

        // 从 user.db 自身的路径推导备份目录，不要求 EveDatabasePaths 额外暴露目录属性 ——
        // 那个记录只负责「四个库在哪」，不该为了备份再多一个派生属性。
        var directory = Path.GetDirectoryName(Path.GetFullPath(paths.User)) ?? ".";
        _backupDirectory = Path.Combine(directory, "backups", "user");
    }

    /// <inheritdoc />
    public BackupResult Backup(int keep = 5)
    {
        if (!File.Exists(_userPath))
        {
            return new BackupResult(null, 0, 0, "user.db 不存在");
        }

        try
        {
            Directory.CreateDirectory(_backupDirectory);

            var stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
            var target = Path.Combine(_backupDirectory, $"user-{stamp}.db");

            // 同一秒内重复备份会撞名 —— 加序号而不是覆盖（覆盖会丢上一份）。
            var suffix = 1;
            while (File.Exists(target))
            {
                target = Path.Combine(_backupDirectory, $"user-{stamp}-{suffix}.db");
                suffix++;
            }

            using (var connection = new SqliteConnection(new SqliteConnectionStringBuilder
            {
                DataSource = _userPath,
                Mode = SqliteOpenMode.ReadOnly,
            }.ToString()))
            {
                connection.Open();

                using var command = connection.CreateCommand();
                // VACUUM INTO 需要一个尚不存在的目标路径。
                command.CommandText = "VACUUM INTO $" + "target";
                command.Parameters.AddWithValue("$target", target);
                command.ExecuteNonQuery();
            }

            var bytes = new FileInfo(target).Length;
            var cleaned = Cleanup(keep);

            return new BackupResult(target, bytes, cleaned, null);
        }
        catch (SqliteException ex)
        {
            return new BackupResult(null, 0, 0, "数据库错误：" + ex.Message);
        }
        catch (IOException ex)
        {
            return new BackupResult(null, 0, 0, "磁盘或权限问题：" + ex.Message);
        }
        catch (UnauthorizedAccessException ex)
        {
            return new BackupResult(null, 0, 0, "没有写入权限：" + ex.Message);
        }
    }

    /// <inheritdoc />
    public BackupResult? BackupIfNeededToday(int keep = 5)
    {
        var today = DateTime.Now.ToString("yyyyMMdd", CultureInfo.InvariantCulture);

        var existing = ListBackups()
            .FirstOrDefault(path => Path.GetFileName(path).Contains("user-" + today, StringComparison.Ordinal));

        if (existing is not null)
        {
            // 今天已经备过 —— 不重复占空间。
            return null;
        }

        return Backup(keep);
    }

    /// <inheritdoc />
    public IReadOnlyList<string> ListBackups()
    {
        if (!Directory.Exists(_backupDirectory))
        {
            return [];
        }

        return Directory
            .EnumerateFiles(_backupDirectory, "user-*.db")
            .OrderByDescending(path => path, StringComparer.Ordinal)
            .ToList();
    }

    /// <summary>删掉超出保留数的旧备份，返回删除数。</summary>
    /// <remarks>只删自己的 <c>user-*.db</c>，不碰迁移前快照。</remarks>
    private int Cleanup(int keep)
    {
        var all = ListBackups();
        var excess = all.Skip(Math.Max(1, keep)).ToList();
        var removed = 0;

        foreach (var path in excess)
        {
            try
            {
                File.Delete(path);
                removed++;
            }
            catch (IOException)
            {
                // 单个删不掉（被占用）不影响其它，下次再试。
            }
        }

        return removed;
    }
}
