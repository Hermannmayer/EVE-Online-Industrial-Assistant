namespace Eve.Infrastructure.Data;

/// <summary>四个 SQLite 库的别名，同时也是 ATTACH 后的 schema 名。</summary>
public enum DatabaseAlias
{
    /// <summary>静态参考数据（SDE 派生的类型、配方、蓝图）。</summary>
    Ref,

    /// <summary>市场数据（价格、成交量、历史）。</summary>
    Market,

    /// <summary>用户数据（库存、计划、人物配置）。**唯一可写的库。**</summary>
    User,

    /// <summary>蓝图库存。</summary>
    Blueprint,
}

/// <summary>四个库的文件路径。路径由组合根决定，本类型不做探测。</summary>
/// <param name="Ref">参考库。</param>
/// <param name="Market">市场库。</param>
/// <param name="User">用户库。</param>
/// <param name="Blueprint">蓝图库。</param>
public sealed record EveDatabasePaths(string Ref, string Market, string User, string Blueprint)
{
    /// <summary>按别名取路径。</summary>
    /// <param name="alias">库别名。</param>
    /// <returns>该库的绝对或相对路径。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public string For(DatabaseAlias alias) => alias switch
    {
        DatabaseAlias.Ref => Ref,
        DatabaseAlias.Market => Market,
        DatabaseAlias.User => User,
        DatabaseAlias.Blueprint => Blueprint,
        _ => throw new ArgumentOutOfRangeException(nameof(alias), alias, "未知的数据库别名"),
    };

    /// <summary>ATTACH 时使用的 schema 名，与 v1 的别名拼写一致。</summary>
    /// <param name="alias">库别名。</param>
    /// <returns>SQL 里使用的短名。</returns>
    /// <remarks>纯函数，无副作用。</remarks>
    public static string SchemaName(DatabaseAlias alias) => alias switch
    {
        DatabaseAlias.Ref => "ref",
        DatabaseAlias.Market => "mkt",
        DatabaseAlias.User => "user",
        DatabaseAlias.Blueprint => "bp",
        _ => throw new ArgumentOutOfRangeException(nameof(alias), alias, "未知的数据库别名"),
    };
}
